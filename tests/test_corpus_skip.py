import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from skills.audit.engine import c_evidence, c_io, c_precheck, c_report, c_scope, procs
from skills.audit.engine.profiles import PROFILE_TABLE
from tests.fixtures import init_repo
from tests.test_c_engine import (
    InjectedStop, _anchor_bytes, _assert_success, _deps, _engine, _json, _run_dir, _run_id,
)


def _commit(root, path):
    procs.run_subprocess(["git", "add", "--", path], cwd=root, check=True)
    procs.run_subprocess(
        ["git", "-c", "user.name=fixture", "-c", "user.email=fixture.invalid",
         "commit", "-qm", "add fixture"], cwd=root, check=True,
    )


def _skipped_lines(report):
    section = report.split("\n## 対象\n", 1)[1].split("\n## 所見\n", 1)[0]
    return [line for line in section.splitlines() if line.startswith("- skipped: ")]


class CorpusSkipTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.directory / "repo"
        self.root.mkdir()
        self.config = init_repo(self.root)

    def scope(self):
        return c_scope.compute_scope(self.root, self.config, "standard", "full", PROFILE_TABLE)

    def remove_document(self):
        os.rename(self.root / "docs/b.md", self.directory / "saved-b.md")

    def symlink_document(self):
        self.remove_document()
        (self.root / "docs/b.md").symlink_to("a.md")

    def assert_scope_warnings(self, expected, corpus):
        for path, reason in expected.items():
            with self.assertRaises(c_io.IoRejected) as failure:
                c_io.stat_regular(self.root, path)
            self.assertEqual(failure.exception.reason, reason)
        result = self.scope()
        self.assertEqual(result["corpus"], corpus)
        self.assertEqual(result["documents"], corpus)
        computed = c_scope.compute_corpus(self.root, self.config)
        self.assertIs(type(computed), list)
        self.assertEqual(computed, corpus)
        self.assertEqual(result["warnings"], sorted(f"corpus-skipped:{reason}:{path}"
                                                    for path, reason in expected.items()))
        return result

    def test_tracked_symlink_broken_symlink_and_fifo(self):
        path = self.root / "docs/b.md"
        self.remove_document()
        absent = self.scope()
        for name, target, reason in (("symlink", "a.md", "symlink-component"),
                                     ("broken", "absent.md", "symlink-component"),
                                     ("fifo", None, "not-regular")):
            with self.subTest(name=name):
                if target is None:
                    os.mkfifo(path)
                else:
                    path.symlink_to(target)
                try:
                    result = self.assert_scope_warnings({"docs/b.md": reason}, ["docs/a.md"])
                    self.assertEqual({k: v for k, v in result.items() if k != "warnings"},
                                     {k: v for k, v in absent.items() if k != "warnings"})
                finally:
                    os.rename(path, self.directory / name)

    def test_tracked_document_below_symlink(self):
        parent = self.root / "docs/sub"
        parent.mkdir()
        (parent / "s.md").write_text("# S\n", encoding="utf-8")
        _commit(self.root, "docs/sub/s.md")
        os.rename(parent, self.directory / "saved-sub")
        outside = self.directory / "external"
        outside.mkdir()
        parent.symlink_to(outside)
        self.assert_scope_warnings({"docs/sub": "symlink-component", "docs/sub/s.md": "symlink-component"},
                                   ["docs/a.md", "docs/b.md"])

    def test_untracked_symlink_and_fifo(self):
        (self.root / "docs/link.md").symlink_to("a.md")
        os.mkfifo(self.root / "docs/new.md")
        self.assert_scope_warnings({"docs/link.md": "symlink-component"},
                                   ["docs/a.md", "docs/b.md"])

    def test_paths_outside_document_globs_and_deleted_document_do_not_warn(self):
        self.assert_scope_warnings({}, ["docs/a.md", "docs/b.md"])
        self.remove_document()
        (self.root / "src/link.md").symlink_to("app.py")
        os.mkfifo(self.root / "src/new.md")
        self.assert_scope_warnings({}, ["docs/a.md"])

    def test_precheck_reports_same_warning_and_select_scope_scans_once(self):
        self.symlink_document()
        expected = ["corpus-skipped:symlink-component:docs/b.md"]
        with mock.patch.object(c_scope, "compute_corpus", wraps=c_scope.compute_corpus) as compute:
            scope, _, _ = c_scope.select_scope(self.root, self.config, None, "full", PROFILE_TABLE)
        compute.assert_called_once()
        self.assertEqual(scope["warnings"], expected)
        self.assertEqual(c_precheck.preview(self.root, full=True, profile="standard")["warnings"], expected)

    def run_audit(self, hooks=None):
        return _engine().run(self.root, full=True, profile="standard", deps=_deps(hooks=hooks))

    def report(self, result):
        _assert_success(self, result)
        return (self.root / result["reportPath"]).read_text(encoding="utf-8")

    def report_after_skip(self, path):
        before = self.run_audit()
        self.assertEqual(_skipped_lines(self.report(before)), [])
        if path == "docs/b.md":
            self.symlink_document()
        else:
            link = self.root / path
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(self.root / "docs/a.md")
            _commit(self.root, path)
        after = self.run_audit()
        self.assertEqual((after["outcome"], after["exitCode"]), (before["outcome"], before["exitCode"]), after)
        return self.report(after)

    def test_report_lists_skipped_path_after_impacted(self):
        report = self.report_after_skip("docs/b.md")
        self.assertEqual(_skipped_lines(report), ["- skipped: docs/b.md (symlink-component)"])
        self.assertIn("- docs/a.md\n- skipped: docs/b.md (symlink-component)\n\n## 所見\n", report)

    def test_report_redacts_email_and_counts_it(self):
        report = self.report_after_skip("docs/contact" + "@" + "example.invalid.md")
        self.assertNotIn("@", report)
        self.assertEqual(_skipped_lines(report), ["- skipped: docs/`<email>` (symlink-component)"])
        self.assertIn("\n- redacted: 1\n\n## 判定\n", report)

    def test_report_redacts_forbidden_path_fragment(self):
        report = self.report_after_skip("docs" + c_report.FORBIDDEN_FRAGMENTS[0] + "b.md")
        self.assertEqual(_skipped_lines(report), ["- skipped: `<path>` (symlink-component)"])
        self.assertIn("\n- redacted: 1\n\n## 判定\n", report)

    def test_report_keeps_newline_and_colon_in_one_warning_row(self):
        self.config["corpus"]["docGlobs"] = ["docs/*.md"]
        (self.root / ".claude/docaudit.json").write_text(json.dumps(self.config), encoding="utf-8")
        report = self.report_after_skip("docs/first:part:\nWARN second.md")
        rows = _skipped_lines(report)
        self.assertEqual(len(rows), 1)
        self.assertNotIn(": WARN ", rows[0])
        self.assertNotIn("\nWARN second.md", report)
        self.assertIn("docs/first:part:", rows[0])
        self.assertTrue(rows[0].endswith("second.md (symlink-component)"))

    def test_report_and_scope_omit_excluded_symlink(self):
        self.config["corpus"]["excludeDocGlobs"] = ["docs/b.md"]
        (self.root / ".claude/docaudit.json").write_text(json.dumps(self.config), encoding="utf-8")
        report = self.report_after_skip("docs/b.md")
        self.assertEqual(_skipped_lines(report), [])
        self.assert_scope_warnings({}, ["docs/a.md"])

    def test_report_ignores_other_warnings(self):
        facts = {"runId": "20260101T000000Z-x", "profileName": "standard", "verdict": "CONSISTENT"}
        before = c_report.render(facts).encode()
        self.assertEqual(_skipped_lines(before.decode()), [])
        self.assertEqual(c_report.render(dict(facts, warnings=[
            "heuristic-skip:docs/x.md", "impact-outside-corpus:docs/y.md", "heuristic-saturation",
        ])).encode(), before)

    def test_skip_warning_leaves_decision_section_unchanged(self):
        base = {"runId": "20260101T000000Z-x", "profileName": "standard"}
        decisions = ({"verdict": "CONSISTENT"}, {"verdict": "REFUSED", "reason": "seal-drift"})
        for decision in decisions:
            with self.subTest(verdict=decision["verdict"]):
                facts = base | decision
                before = c_report.render(facts)
                after = c_report.render(dict(facts, warnings=[
                    "corpus-skipped:symlink-component:docs/b.md",
                ]))
                before_section = before.split("\n## 判定\n", 1)[1].split("\n## ", 1)[0]
                after_section = after.split("\n## 判定\n", 1)[1].split("\n## ", 1)[0]
                self.assertEqual(before_section, after_section)

    def test_audit_skip_warning_does_not_add_decision_reason(self):
        report = self.report_after_skip("docs/b.md")
        section = report.split("\n## 判定\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("- CONSISTENT", section.splitlines())
        self.assertEqual([line for line in section.splitlines() if line.startswith("- reason:")], [])

    def test_impacted_path_does_not_match_skipped_row(self):
        facts = {
            "runId": "20260101T000000Z-x", "profileName": "standard", "verdict": "CONSISTENT",
            "impacted": [{"path": "skipped: notes.md"}, {"path": "docs/skipped: x.md"}],
        }
        before = c_report.render(facts)
        self.assertEqual(_skipped_lines(before), [])
        after = c_report.render(dict(facts, warnings=["corpus-skipped:symlink-component:docs/b.md"]))
        self.assertEqual(_skipped_lines(after), ["- skipped: docs/b.md (symlink-component)"])
        for report in (before, after):
            section = report.split("\n## 対象\n", 1)[1].split("\n## 所見\n", 1)[0]
            self.assertIn("- skipped:&#32;notes.md", section.splitlines())
            self.assertIn("- docs/skipped: x.md", section.splitlines())

    def test_skipped_report_rows_do_not_match_finding_search(self):
        words = ("PASS", "WARN", "FAIL", "None")
        names = [name for word in words for name in
                 (f"{word} first.md", f"docs/x: {word} middle.md", f"docs/x: {word}", word)]
        names.extend((" None.md", "docs/x:  None.md", "docs/first:part:\nWARN second.md"))
        ordinary = ("docs/b.md", "docs/a b.md", "docs/x:y.md", "docs/WARN.md")
        markers = (": PASS ", ": WARN ", ": FAIL ", ":  None")
        facts = {"runId": "20260101T000000Z-x", "profileName": "standard", "verdict": "CONSISTENT"}
        for name in (*names, *ordinary):
            with self.subTest(name=name):
                report = c_report.render(dict(facts, warnings=[f"corpus-skipped:symlink-component:{name}"]))
                rows = _skipped_lines(report)
                self.assertEqual(len(rows), 1)
                section = report.split("\n## 対象\n", 1)[1].split("\n## 所見\n", 1)[0]
                for marker in markers:
                    self.assertNotIn(marker, section)
                if name in ordinary:
                    self.assertEqual(rows, [f"- skipped: {name} (symlink-component)"])

    def test_skipped_report_rows_follow_warning_order(self):
        paths = ("docs/a.md", "docs/c.md")
        report = c_report.render({
            "runId": "20260101T000000Z-x", "profileName": "standard", "verdict": "CONSISTENT",
            "warnings": [f"corpus-skipped:symlink-component:{path}" for path in paths],
        })
        self.assertEqual(_skipped_lines(report), [f"- skipped: {path} (symlink-component)" for path in paths])

    def test_skip_warning_changes_only_its_report_row(self):
        base = {
            "runId": "20260101T000000Z-x", "profileName": "standard",
            "corpus": ["docs/a.md", "docs/b.md"], "changed": ["docs/a.md"],
            "impacted": [{"path": "docs/a.md"}],
        }
        decisions = (
            {"verdict": "CONSISTENT"},
            {"verdict": "REFUSED", "reason": "seal-drift", "refusedChecks": ["x"]},
            {"verdict": "NEEDS_FIX", "findings": [{"path": "docs/a.md", "verdict": "FAIL", "summary": "s"}]},
            {"outcome": "undecided", "reason": "backend-failed"},
        )
        for decision in decisions:
            with self.subTest(decision=decision):
                facts = base | decision
                before = c_report.render(facts).encode()
                after = c_report.render(dict(facts, warnings=["corpus-skipped:symlink-component:docs/b.md"]))
                self.assertEqual(_skipped_lines(after), ["- skipped: docs/b.md (symlink-component)"])
                remaining = b"".join(
                    line for line in after.encode().splitlines(keepends=True) if not line.startswith(b"- skipped: ")
                )
                self.assertEqual(remaining, before)

    def test_impacted_paths_do_not_add_report_rows_or_headings(self):
        paths = ("docs/x\n- skipped: y.md", "docs/a\n## 所見", "docs/z: WARN y.md", "skipped: notes.md", "docs/a.md")
        report = c_report.render({
            "runId": "20260101T000000Z-x", "profileName": "standard", "verdict": "CONSISTENT",
            "impacted": [{"path": path} for path in paths],
        })
        lines = report.splitlines()
        with self.subTest(check="skipped"):
            self.assertEqual([line for line in lines if line.startswith("- skipped: ")], [])
        with self.subTest(check="headings"):
            self.assertEqual([line for line in lines if line.startswith("## ")], list(c_report.REPORT_SECTIONS[1:]))
        section = report.split("\n## 対象\n", 1)[1].split("\n## 所見\n", 1)[0]
        rows = section.split("- impacted: ", 1)[1].splitlines()[1:]
        with self.subTest(check="impacted"):
            self.assertEqual(len(rows), len(paths))
            self.assertTrue(all(row.startswith("- ") for row in rows))
            warn_row = next(row for row in rows if row.startswith("- docs/z: "))
            self.assertNotIn(": WARN ", warn_row)
            self.assertIn("- docs/a.md", rows)
            self.assertIn("- skipped:&#32;notes.md", rows)

    def test_report_counts_redactions_across_skipped_rows(self):
        report = c_report.render({
            "runId": "20260101T000000Z-x", "profileName": "standard", "verdict": "CONSISTENT",
            "warnings": [
                "corpus-skipped:not-regular:docs/c" + "@" + "example.invalid.md",
                "corpus-skipped:not-regular:docs/d" + "@" + "example.invalid.md",
            ],
        })
        self.assertNotIn("@", report)
        findings = report.split("\n## 所見\n", 1)[1].split("\n\n## 判定\n", 1)[0]
        self.assertEqual(findings.splitlines()[-1], "- redacted: 2")

    def resume_after(self, stage):
        def stop(*_args):
            raise InjectedStop(stage)

        with self.assertRaises(InjectedStop):
            self.run_audit(hooks={stage: stop})
        run_id = _run_id(self.root)
        scope_path = _run_dir(self.root, run_id) / "scope.json"
        saved = scope_path.read_bytes()
        result = _engine().resume(self.root, run_id, deps=_deps())
        self.assertEqual(scope_path.read_bytes(), saved)
        return json.loads(saved)["warnings"], self.report(result)

    def test_resume_preserves_scope_warning(self):
        self.symlink_document()
        for stage in ("capability-detected", "sealed"):
            with self.subTest(stage=stage):
                warnings, report = self.resume_after(stage)
                self.assertEqual(warnings, ["corpus-skipped:symlink-component:docs/b.md"])
                self.assertEqual(_skipped_lines(report), ["- skipped: docs/b.md (symlink-component)"])

    def test_resume_scope_without_skipped_documents(self):
        warnings, report = self.resume_after("capability-detected")
        self.assertEqual(warnings, [])
        self.assertEqual(_skipped_lines(report), [])

    def test_removing_only_saved_warning_breaks_seal(self):
        self.symlink_document()
        self.report(self.run_audit())
        anchors = _anchor_bytes(self.root)

        def remove_warning():
            path = _run_dir(self.root) / "scope.json"
            scope = _json(path)
            warning = "corpus-skipped:symlink-component:docs/b.md"
            self.assertIn(warning, scope["warnings"])
            scope["warnings"].remove(warning)
            path.write_bytes(c_evidence.canonical_bytes(scope))

        result = self.run_audit(hooks={"sealed": remove_warning})
        verdict = _json(_run_dir(self.root, result["runId"]) / "verdict.json")
        self.assertEqual((result["outcome"], verdict["verdict"], verdict["reason"]),
                         ("REFUSED", "REFUSED", "seal-drift"))
        self.assertEqual(_anchor_bytes(self.root), anchors)
