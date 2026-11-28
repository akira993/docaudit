"""Audit and precheck behavior before the run opens."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skills.audit.engine import (
    c_cap, c_check, c_engine, c_evidence, c_history, c_io, c_report, c_run, c_scope, c_workflow, cli, procs,
)

from .fixtures import init_repo, simulate_external
from .test_backend_selection import _cap
from .test_c_cap_agy import _agy_home
from .test_c_engine import _deps


class AuditEntryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "repo"
        self.root.mkdir()
        self.config = init_repo(self.root)
        self.state = self.root / c_run.STATE_REL
        self.engine = Path(__file__).resolve().parents[1] / "skills" / "audit" / "engine"

    def write(self, rel, content):
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def configure(self):
        self.write(".claude/docaudit.json", json.dumps(self.config))

    def invoke(self, *args, runtime=None):
        stdout = io.StringIO()
        if runtime is None:
            runtime = _deps(adapters={"L-PROJECT": c_check.adapter})
        with contextlib.redirect_stdout(stdout), mock.patch.object(c_engine, "production", return_value=runtime):
            code = cli.main([*args, "--repo-root", str(self.root)])
        return code, json.loads(stdout.getvalue().splitlines()[-1])

    def artifacts(self):
        def content(path):
            return path.read_bytes() if path.is_file() and not path.is_symlink() else None

        return (
            sorted(path.name for path in (self.state / "runs").glob("*")),
            content(self.state / "history.jsonl"),
            content(self.state / "run-open.json"),
            sorted(path.relative_to(self.root) for path in (self.root / "reports").glob("**/*.md")),
        )

    def assert_no_run(self, reason, *args, runtime=None):
        before = self.artifacts()
        code, output = self.invoke("audit", *args, runtime=runtime)
        self.assertEqual((code, output["nextAction"], output["runId"], output["outcome"], output.get("reason")),
                         (3, "abort", None, None, reason))
        self.assertEqual(self.artifacts(), before)
        if reason != "precheck-blocking":
            self.assertNotIn("checks", output)
        return output

    def assert_opened(self, *args, runtime=None):
        code, output = self.invoke("audit", *args, runtime=runtime)
        self.assertEqual(code, 0, output)
        self.assertTrue(output["runId"], output)
        self.assertTrue((self.state / "runs" / output["runId"]).is_dir())
        return output

    def assert_notice(self, reason):
        code, output = self.invoke("precheck", "--full")
        self.assertEqual(code, 0, output)
        self.assertEqual([row["reason"] for row in output["entry"]], [reason])
        detail = output["entry"][0]["detail"]
        self.assertTrue(detail.endswith("."))
        return detail

    def break_link(self):
        self.write("docs/b.md", "# B\n\n[link](missing.md)\n")

    def remember_closed_run(self):
        self.write(c_history.HISTORY_REL, json.dumps({
            "seq": 1, "ts": "2026-01-01T00:00:00Z", "runId": "older", "kind": "outcome", "data": {},
        }) + "\n")
        self.write(f"{c_run.STATE_REL}/run-open.json", '{"state":"closed","runId":"older"}')
        self.write(f"{c_run.STATE_REL}/runs/older/journal.jsonl", "{}\n")

    def test_broken_link_stops_before_run_and_no_precheck_still_runs_project_layer(self):
        self.remember_closed_run()
        self.break_link()
        self.config["documentChecks"]["frontMatterFields"] = ["title"]
        self.configure()
        self.write(".gitignore", "scratch/\n")
        self.write("scratch/example", "")
        stopped = self.assert_no_run("precheck-blocking", "--full")
        self.assertEqual(stopped["checks"], [{
            "blocking": True, "id": "links:1", "path": "docs/b.md",
            "severity": "FAIL", "summary": "broken relative link: missing.md",
        }])
        self.assertEqual(stopped["ignoredNotTolerated"], ["scratch/"])
        opened = self.assert_opened("--full", "--no-precheck")
        self.assertEqual(opened["outcome"], "NEEDS_FIX")
        self.assertNotIn("checks", opened)
        self.assertEqual(opened["ignoredNotTolerated"], ["scratch/"])

    def test_no_usable_backend_precedes_blocking_link_and_no_precheck_does_not_skip_it(self):
        self.break_link()
        runtime = _deps()
        runtime.capability_resolver = lambda directive, env: _cap()
        for options in ((), ("--no-precheck",), ("--ask-backend",)):
            with self.subTest(options=options):
                self.assert_no_run("backend-unavailable", "--full", *options, runtime=runtime)

    def test_unavailable_explicit_backend_stops_before_run_even_with_another_backend(self):
        runtime = _deps()
        runtime.capability_resolver = lambda directive, env: _cap(codex=True)
        self.assert_no_run("backend-unavailable", "--full", "--backend", "agy", runtime=runtime)

    def test_snapshot_counts_corpus_and_source_and_allows_the_exact_limit(self):
        self.write("src/second.py", "VALUE = 2\n")
        with mock.patch.object(c_scope, "MAX_SNAPSHOT_ENTRIES", 3):
            self.assert_no_run("snapshot-too-large", "--full")
            code, output = self.invoke("precheck", "--full")
            self.assertEqual((code, output["reason"]), (3, "snapshot-too-large"))
        with mock.patch.object(c_scope, "MAX_SNAPSHOT_ENTRIES", 4):
            self.assertEqual(self.assert_opened("--full")["outcome"], "CONSISTENT")

    def test_worktree_entry_limit_stops_above_and_passes_ten_below(self):
        self.write("untracked/item", "data")
        count = len(c_evidence.tree_snapshot(self.root, ()))
        with mock.patch.object(c_evidence, "MAX_TREE_ENTRIES", count - 1):
            self.assert_no_run("worktree-too-large", "--full")
            self.assert_notice("worktree-too-large")
        with mock.patch.object(c_evidence, "MAX_TREE_ENTRIES", count + 10):
            self.assertEqual(self.assert_opened("--full")["outcome"], "CONSISTENT")

    def test_worktree_byte_limit_stops_before_run(self):
        self.write("untracked.data", "x" * 4096)
        with mock.patch.object(c_evidence, "MAX_TREE_BYTES", 4095):
            self.assert_no_run("worktree-too-large", "--full")

    def test_worktree_limit_can_still_be_reached_after_run_creates_directories(self):
        count = len(c_evidence.tree_snapshot(self.root, ()))
        with mock.patch.object(c_evidence, "MAX_TREE_ENTRIES", count):
            code, preview = self.invoke("precheck", "--full")
            self.assertEqual((code, preview["entry"]), (0, []))
            opened = self.assert_opened("--full")
        self.assertEqual((opened["outcome"], opened["reason"]), ("undecided", "worktree-too-large"))

    def test_history_read_precedes_snapshot_limit(self):
        self.write(c_history.HISTORY_REL, "corrupt\n")
        with mock.patch.object(c_scope, "MAX_SNAPSHOT_ENTRIES", 1):
            self.assert_no_run("history-corrupt", "--full")
            code, output = self.invoke("precheck", "--full")
            self.assertEqual((code, output["reason"]), (3, "history-corrupt"))

    def test_report_directory_precedes_worktree_limit(self):
        self.write("reports", "not a directory")
        with mock.patch.object(c_evidence, "MAX_TREE_ENTRIES", 1):
            self.assert_no_run("not-directory", "--full")
        self.assert_notice("not-directory")

    def test_report_then_anchor_directory_then_tree_override_a_broken_link(self):
        self.break_link()
        with mock.patch.object(c_evidence, "MAX_TREE_ENTRIES", 1):
            self.assert_no_run("worktree-too-large", "--full")
            anchor_dir = self.root / c_history.ANCHOR_DIR
            anchor_dir.parent.mkdir(parents=True)
            anchor_dir.symlink_to(self.base / "missing", target_is_directory=True)
            self.assert_no_run("symlink-component", "--full")
            self.write("reports", "not a directory")
            self.assert_no_run("not-directory", "--full")

    def test_report_path_exhaustion_stops_before_open(self):
        original = c_io.stat_regular

        def occupied(repo, path, *args, **kwargs):
            if path.startswith("reports/"):
                return object()
            return original(repo, path, *args, **kwargs)

        with mock.patch.object(c_io, "stat_regular", side_effect=occupied):
            self.assert_no_run("path-exhausted", "--full")
            self.assert_notice("path-exhausted")

    def test_report_checks_permission_of_closest_existing_parent(self):
        self.config["report"]["path"] = "reports/new/future/audit_<YYYY-MM-DD>.md"
        self.configure()
        denied = self.root / "reports"
        denied.mkdir()
        access = os.access

        def permissions(path, mode, *args, **kwargs):
            if Path(path).resolve() == denied.resolve() and mode == os.W_OK | os.X_OK:
                return False
            return access(path, mode, *args, **kwargs)

        with mock.patch.object(c_report.os, "access", side_effect=permissions):
            self.assert_no_run("report-unwritable", "--full")
            self.assert_notice("report-unwritable")
        self.assertFalse((denied / "new").exists())

    def test_full_checks_anchor_directory_and_incremental_keeps_history_reason(self):
        anchor_dir = self.root / c_history.ANCHOR_DIR
        anchor_dir.parent.mkdir(parents=True)
        anchor_dir.symlink_to(self.base / "missing", target_is_directory=True)
        self.assert_no_run("symlink-component", "--full")
        self.assert_notice("symlink-component")
        self.assert_no_run("history-corrupt")

    def test_incremental_missing_anchor_precedes_backend_and_precheck_still_refuses(self):
        runtime = _deps()
        runtime.capability_resolver = mock.Mock(return_value=_cap())
        self.assert_no_run("anchor-missing", runtime=runtime)
        runtime.capability_resolver.assert_not_called()
        code, output = self.invoke("precheck")
        self.assertEqual((code, output["reason"]), (3, "anchor-missing"))

    def test_full_ignores_broken_anchor_files_and_reads_only_requested_profile_incrementally(self):
        self.write(f"{c_history.ANCHOR_DIR}/focused.json", "corrupt")
        self.assertEqual(self.assert_opened("--full", "--profile", "standard")["outcome"], "CONSISTENT")
        self.assertEqual(self.assert_opened("--profile", "standard")["outcome"], "CONSISTENT")
        self.write(f"{c_history.ANCHOR_DIR}/standard.json", "corrupt")
        self.assert_no_run("history-corrupt", "--profile", "standard")
        code, output = self.invoke("audit", "--full", "--profile", "standard")
        self.assertEqual((code, output["reason"]), (4, "history-corrupt"))
        self.assertTrue((self.state / "runs" / output["runId"]).is_dir())

    def test_open_run_has_priority_over_links_backend_and_report_errors(self):
        with c_io.RepoRoot(self.root) as repo:
            handle = c_run.open_run(repo, "standard")
            try:
                self.break_link()
                self.write("reports", "not a directory")
                self.write(".gitignore", "scratch/\n")
                self.write("scratch/ignored", "")
                runtime = _deps()
                runtime.capability_resolver = mock.Mock(return_value=_cap())
                in_progress = self.assert_no_run("run-in-progress", "--full", "--ask-backend", runtime=runtime)
            finally:
                c_run._release_lease(handle)
                os.close(handle.state_dir_fd)
        interrupted = self.assert_no_run("run-interrupted-resume-required", "--full", "--ask-backend", runtime=runtime)
        runtime.capability_resolver.assert_not_called()
        self.assertNotIn("ignoredNotTolerated", in_progress)
        self.assertNotIn("ignoredNotTolerated", interrupted)

    def test_precheck_reports_run_open_while_another_process_holds_the_lease(self):
        with c_io.RepoRoot(self.root) as repo:
            handle = c_run.open_run(repo, "standard")
            try:
                result = subprocess.run(
                    [sys.executable, "-B", str(self.engine), "precheck", "--full", "--repo-root", str(self.root)],
                    timeout=4, capture_output=True, text=True, check=True,
                )
            finally:
                c_run._release_lease(handle)
                os.close(handle.state_dir_fd)
        entries = json.loads(result.stdout)["entry"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["reason"], "run-open")
        self.assertIn("running", entries[0]["detail"])
        self.assertIn(handle.run_id, entries[0]["detail"])
        self.assertEqual(self.assert_notice("run-open"), entries[0]["detail"])

    def test_focused_opens_with_broken_links(self):
        self.break_link()
        self.assertEqual(self.assert_opened("--full", "--profile", "focused")["outcome"], "CONSISTENT")

    def test_worktree_special_files_and_project_warnings_do_not_stop_audit(self):
        self.config["documentChecks"]["frontMatterFields"] = ["title"]
        self.configure()
        self.write("docs/a.md", "# A\n\n`.claude/state/docaudit/missing.txt`\n")
        os.mkfifo(self.root / "pipe")
        (self.root / "dangling").symlink_to("absent")
        with socket.socket(socket.AF_UNIX) as endpoint:
            endpoint.bind(str(self.root / "sock"))
            code, preview = self.invoke("precheck", "--full")
            self.assertEqual(code, 0, preview)
            self.assertEqual(preview["entry"], [])
            warnings = preview["checks"]
            self.assertTrue(warnings)
            self.assertTrue(all(item["severity"] == "WARN" and not item["blocking"] for item in warnings))
            self.assertTrue(any(".claude/state/docaudit/missing.txt" in item["summary"] for item in warnings))
            self.assertEqual(self.assert_opened("--full")["outcome"], "CONSISTENT")

    def test_entry_never_executes_external_project_check(self):
        marker = self.base / "external.called"
        self.config["projectChecks"] = [{
            "id": "external", "argv": [sys.executable, "-c", f"open({str(marker)!r}, 'w').close()"], "timeoutSec": 1,
        }]
        self.configure()
        self.break_link()
        self.assert_no_run("precheck-blocking", "--full")
        self.assertFalse(marker.exists())

    def test_precheck_and_audit_call_the_same_entry_function(self):
        with mock.patch.object(c_engine, "_check_entry", wraps=c_engine._check_entry) as entry:
            code, output = self.invoke("precheck", "--full")
            self.assertEqual(code, 0, output)
            self.assert_opened("--full")
        self.assertEqual(entry.call_count, 2)
        self.assertIsNone(entry.call_args_list[0].kwargs.get("dependencies"))
        self.assertIsNotNone(entry.call_args_list[1].kwargs["dependencies"])

    def test_ignored_paths_use_directory_names_and_remove_protected_or_tolerated_items(self):
        self.write(".gitignore", ".claude/\ntasks/\n__pycache__/\ntolerated/\nreports/\nabsent/\nbad*name/\n")
        self.write("skills/audit/engine/fixture.py", "")
        procs.run_subprocess(["git", "add", "skills/audit/engine/fixture.py"], cwd=self.root, check=True)
        self.write(".tool-records/.gitignore", "*\n")
        self.write(".tool-records/child", "inside")
        self.write("tasks/todo.md", "task")
        self.write("skills/audit/engine/__pycache__/x.pyc", "cache")
        self.write("tolerated/child", "")
        self.write("reports/draft", "")
        self.write(f"{c_run.STATE_REL}/untracked", "")
        self.write("bad*name/child", "")
        self.config["worktree"] = {"tolerateChangesIn": ["tolerated/"]}
        self.configure()
        code, output = self.invoke("precheck", "--full")
        self.assertEqual(code, 0, output)
        self.assertEqual(output["ignoredNotTolerated"], [
            ".tool-records/", "skills/audit/engine/__pycache__/", "tasks/",
        ])

    def test_ignored_paths_do_not_offer_children_of_a_rejected_directory(self):
        self.write(".claude/child", "")
        self.write("with-tracked/file", "")
        self.write("with-tracked/child", "")
        procs.run_subprocess(["git", "add", "with-tracked/file"], cwd=self.root, check=True)
        ignored = {".claude/", ".claude/child", "with-tracked/", "with-tracked/child"}
        with mock.patch.object(c_evidence, "_git_ignored_paths", return_value=ignored):
            code, output = self.invoke("precheck", "--full")
        self.assertEqual(code, 0, output)
        self.assertEqual(output["ignoredNotTolerated"], [])

    def test_ignored_paths_exclude_corpus_in_ignored_directory_when_gitignore_is_disabled(self):
        self.write(".gitignore", "docs/private/\n")
        self.write("docs/private/a.md", "doc")
        self.write("docs/private/sample.txt", "other")
        self.config["corpus"]["respectGitignore"] = False
        self.configure()
        code, output = self.invoke("precheck", "--full")
        self.assertEqual(code, 0, output)
        self.assertEqual(output["ignoredNotTolerated"], [])

    def test_ignored_paths_have_bounded_git_calls_for_a_thousand_entries(self):
        self.write(".gitignore", "ignored-*.dat\n")
        for index in range(1000):
            self.write(f"ignored-{index:04}.dat", "")
        with mock.patch.object(procs, "run_subprocess", wraps=procs.run_subprocess) as run:
            code, output = self.invoke("precheck", "--full")
        self.assertEqual(code, 0, output)
        self.assertEqual(len(output["ignoredNotTolerated"]), 1000)
        self.assertLessEqual(run.call_count, 7)
        self.assertFalse(any(call.args[0][1] == "check-ignore" for call in run.call_args_list))

    def test_ignored_paths_are_in_choose_backend_workflow_and_post_open_abort(self):
        self.write(".gitignore", "scratch/\n")
        self.write("scratch/data", "")
        code, choice = self.invoke("audit", "--full", "--ask-backend", runtime=self.runtime_with(codex=True, agy=True))
        self.assertEqual((code, choice["nextAction"], choice["ignoredNotTolerated"]),
                         (0, "choose-backend", ["scratch/"]))
        runtime = _deps(adapters={"L-DOC": c_workflow.adapter})
        runtime.capability_resolver = lambda directive, env: _cap(workflow=True)
        code, invoked = self.invoke("audit", "--full", runtime=runtime)
        self.assertEqual((code, invoked["nextAction"], invoked["ignoredNotTolerated"]),
                         (0, "invoke-workflow", ["scratch/"]))
        simulate_external(self.root, invoked["runId"])
        code, closed = self.invoke("resume", invoked["runId"], runtime=runtime)
        self.assertEqual((code, closed["nextAction"]), (0, "done"))
        self.assertNotIn("ignoredNotTolerated", closed)

        with mock.patch.object(c_run, "open_run", side_effect=PermissionError("fixture")):
            code, refused = self.invoke("audit", "--full")
        self.assertEqual((code, refused["reason"], refused["runId"], refused["ignoredNotTolerated"]),
                         (4, "PermissionError", None, ["scratch/"]))

        with mock.patch.object(c_engine, "_drive_new", side_effect=PermissionError("fixture")):
            code, aborted = self.invoke("audit", "--full")
        self.assertEqual((code, aborted["nextAction"], aborted["ignoredNotTolerated"]),
                         (4, "abort", ["scratch/"]))
        self.assertTrue(aborted["runId"])

    def runtime_with(self, **availability):
        runtime = _deps()
        runtime.capability_resolver = lambda directive, env: _cap(**availability)
        return runtime

    def fake_backends(self, *, codex_ok=True, agy_ok=True):
        executables = self.base / "bin"
        executables.mkdir()
        calls = self.base / "backend.calls"
        commands = {
            "codex": f'echo "codex fixture"; exit {0 if codex_ok else 1}',
            "agy": f'echo "{c_cap.AGY_MODEL}"; exit {0 if agy_ok else 1}',
            "claude": "exit 1",
        }
        for name, command in commands.items():
            path = executables / name
            path.write_text(f"#!/bin/sh\nprintf '%s\\n' {name} >> {shlex.quote(str(calls))}\n{command}\n", encoding="utf-8")
            path.chmod(0o700)
        codex_home = self.base / "codex"
        codex_home.mkdir()
        (codex_home / "auth.json").write_text("{}", encoding="utf-8")
        agy_home = _agy_home(self.base / "agy")
        environment = {
            "PATH": str(executables) + os.pathsep + os.defpath, "HOME": str(self.base),
            "CODEX_HOME": str(codex_home), "AGY_HOME": str(agy_home),
            "TMPDIR": str(self.base),
        }
        return environment, calls

    def test_precheck_never_launches_codex_agy_or_claude(self):
        environment, calls = self.fake_backends()
        with mock.patch.dict(os.environ, environment, clear=True):
            result = subprocess.run(
                [sys.executable, "-B", str(self.engine), "precheck", "--full", "--repo-root", str(self.root)],
                timeout=10, text=True, capture_output=True, check=True,
            )
        self.assertEqual(json.loads(result.stdout)["entry"], [])
        self.assertFalse(calls.exists())

    def test_backend_probe_launches_each_fake_command_at_most_twice(self):
        environment, calls = self.fake_backends()
        runtime = _deps()
        runtime.capability_resolver = c_cap.detect
        with mock.patch.dict(os.environ, environment, clear=True):
            for options, action in (((), "done"), (("--ask-backend",), "choose-backend")):
                with self.subTest(options=options):
                    calls.write_text("", encoding="utf-8")
                    code, output = self.invoke("audit", "--full", *options, runtime=runtime)
                    self.assertEqual((code, output["nextAction"]), (0, action))
                    self.assertCountEqual(calls.read_text(encoding="utf-8").splitlines(),
                                          ["codex", "codex", "agy", "agy"])

    def test_asking_with_one_or_zero_backends_does_not_repeat_the_probe(self):
        environment, calls = self.fake_backends(agy_ok=False)
        runtime = _deps()
        runtime.capability_resolver = c_cap.detect
        args = ("--full", "--ask-backend")
        with mock.patch.dict(os.environ, environment, clear=True):
            self.assertEqual(self.assert_opened(*args, runtime=runtime)["nextAction"], "done")
            self.assertCountEqual(calls.read_text(encoding="utf-8").splitlines(), ["codex", "codex", "agy"])
            calls.write_text("", encoding="utf-8")
            os.environ["CODEX_HOME"] = str(self.base / "missing")
            self.assert_no_run("backend-unavailable", *args, runtime=runtime)
            self.assertCountEqual(calls.read_text(encoding="utf-8").splitlines(), ["codex", "codex", "agy"])

    def assert_links_pass(self):
        before = self.artifacts()
        code, preview = self.invoke("precheck", "--full")
        self.assertEqual(code, 0, preview)
        self.assertFalse(any(item["blocking"] for item in preview["checks"] if item["id"].startswith("links:")),
                         preview["checks"])
        self.assertEqual(self.artifacts(), before)
        result = c_engine.run(
            self.root, full=True, profile="standard", deps=_deps(adapters={"L-PROJECT": c_check.adapter}),
        )
        self.assertEqual((result["exitCode"], result["nextAction"], result["outcome"]),
                         (0, "done", "CONSISTENT"), result)
        self.assertTrue((self.state / "runs" / result["runId"]).is_dir())
        return preview["checks"], result["runId"]

    def test_links_to_new_report_directory_resolve_with_or_without_trailing_slash(self):
        self.write("docs/a.md", "# A\n\n[r](../reports/) [r](../reports) [r](../reports/../reports/./)\n")
        self.assertFalse((self.root / "reports").exists())
        self.assert_links_pass()

    def test_links_to_new_state_paths_resolve_but_path_token_keeps_its_warning(self):
        paths = (
            ".claude/state/", ".claude/state/docaudit/", ".claude/state/docaudit/anchors/",
            ".claude/state/docaudit/lease", ".claude/state/docaudit/lease.json",
            ".claude/state/docaudit/mutex", ".claude/state/docaudit/run-open.json",
        )
        links = "\n".join(f"[state](../{path})" for path in paths)
        self.write("docs/a.md", f"# A\n\n{links}\n\n`.claude/state/docaudit/anchors`\n")
        self.assertFalse(self.state.exists())
        checks, _ = self.assert_links_pass()
        existence = [item for item in checks if item["id"].startswith("existence:")]
        self.assertEqual([(item["severity"], item["blocking"]) for item in existence], [("WARN", False)])

    def test_missing_links_outside_the_created_paths_remain_blocking(self):
        run_id = "20260101T000000Z-00000000"
        for target in (
            "../reports/nope.md", "../missing/", "../.claude/state/docaudit/history.jsonl",
            "../reports/audit_2026-01-01.md", f"../.claude/state/docaudit/runs/{run_id}/",
            f"../.claude/state/docaudit/runs/{run_id}/journal.jsonl",
        ):
            with self.subTest(target=target), mock.patch.object(c_run, "_run_id", return_value=run_id):
                self.write("docs/a.md", f"# A\n\n[missing]({target})\n")
                stopped = self.assert_no_run("precheck-blocking", "--full")
                self.assertEqual([item["summary"] for item in stopped["checks"]],
                                 [f"broken relative link: {target}"])

    def test_existing_invalid_link_target_still_fails(self):
        self.state.mkdir(parents=True)
        (self.state / "lease").symlink_to("absent")
        self.write("docs/a.md", "# A\n\n[lease](../.claude/state/docaudit/lease)\n")
        stopped = self.assert_no_run("precheck-blocking", "--full")
        self.assertEqual([item["summary"] for item in stopped["checks"]],
                         ["broken relative link: ../.claude/state/docaudit/lease"])

    def test_custom_report_paths_match_only_the_planned_parent_directories(self):
        self.config["report"]["path"] = "out/a/b/audit_<YYYY-MM-DD>[_NN].md"
        self.configure()
        for target in ("../out/x/", "../reports/"):
            with self.subTest(target=target):
                self.write("docs/a.md", f"# A\n\n[missing]({target})\n")
                self.assert_no_run("precheck-blocking", "--full")
        self.write("docs/a.md", "# A\n\n[parent](../out/a/)\n")
        self.assert_links_pass()

    def test_entry_link_targets_match_paths_created_before_the_project_adapter(self):
        templates = ("reports/audit_<YYYY-MM-DD>[_NN].md", "out/a/b/audit_<YYYY-MM-DD>[_NN].md")
        for template in templates:
            with self.subTest(template=template), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                config = init_repo(root)
                config["report"]["path"] = template
                (root / ".claude/docaudit.json").write_text(json.dumps(config), encoding="utf-8")
                planned = []
                at_project = []
                builtin = c_check._builtin

                def snapshot():
                    paths = set()
                    for current, directories, files in root.walk():
                        if current == root and ".git" in directories:
                            directories.remove(".git")
                        paths.update((current / name).relative_to(root).as_posix()
                                     for name in directories + files)
                    return paths

                def capture_entry(ctx, **kwargs):
                    if "created_link_targets" in kwargs:
                        planned.append(kwargs["created_link_targets"])
                    return builtin(ctx, **kwargs)

                def capture_project(ctx):
                    at_project.append(snapshot())
                    return c_check.adapter(ctx)

                before = snapshot()
                runtime = _deps(adapters={"L-PROJECT": capture_project})
                with mock.patch.object(c_check, "_builtin", side_effect=capture_entry):
                    result = c_engine.run(root, full=True, profile="standard", deps=runtime)
                self.assertEqual(result["outcome"], "CONSISTENT", result)
                self.assertEqual((len(planned), len(at_project)), (1, 1))
                run_dir = f"{c_run.STATE_REL}/runs/{result['runId']}"
                created = {path for path in at_project[0] - before
                           if not (path == run_dir or path.startswith(run_dir + "/"))}
                self.assertEqual(set(planned[0]) - before, created)

    def test_links_to_existing_run_paths_still_resolve_on_second_audit(self):
        self.write("docs/a.md", "# A\n\n[r](../reports/) [state](../.claude/state/docaudit/anchors/)\n")
        first_checks, first_id = self.assert_links_pass()
        self.assertTrue((self.root / "reports").is_dir())
        self.assertTrue((self.state / "anchors").is_dir())
        second_checks, second_id = self.assert_links_pass()
        self.assertEqual(first_checks, second_checks)
        self.assertNotEqual(first_id, second_id)
