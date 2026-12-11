"""Run state after refusing an unsafe lease information path."""

from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import signal
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skills.audit.engine import c_check, c_engine, c_io, c_run, cli

from .fixtures import init_repo
from .test_c_engine import _deps


def _timed_out(signum, frame):
    raise TimeoutError("Lease refusal test exceeded 30 seconds")


class LeaseRefusalTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, _timed_out))
        signal.alarm(30)

    def tearDown(self):
        signal.alarm(0)

    def make_repo(self, root, *, closed=False):
        init_repo(root)
        state = root / c_run.STATE_REL
        state.mkdir(parents=True)
        if closed:
            (state / "run-open.json").write_bytes(b'{"state":"closed","runId":"older"}')
            (state / "history.jsonl").write_text(json.dumps({
                "seq": 1, "ts": "2026-01-01T00:00:00Z", "runId": "older", "kind": "outcome", "data": {},
            }) + "\n", encoding="utf-8")
            (state / "runs" / "older").mkdir(parents=True)
            (state / "runs" / "older" / "journal.jsonl").write_bytes(b"{}\n")
        return state

    def invoke(self, root):
        stdout = io.StringIO()
        runtime = _deps(adapters={"L-PROJECT": c_check.adapter})
        with contextlib.redirect_stdout(stdout), mock.patch.object(c_engine, "production", return_value=runtime):
            code = cli.main(["audit", "--full", "--repo-root", str(root)])
        return code, json.loads(stdout.getvalue().splitlines()[-1])

    def artifacts(self, state):
        def content(name):
            path = state / name
            return path.read_bytes() if not path.is_symlink() and path.is_file() else None

        return {
            "run-open.json": content("run-open.json"),
            "history.jsonl": content("history.jsonl"),
            "runs": sorted(path.name for path in (state / "runs").glob("*")),
            "temporary files": sorted(str(path.relative_to(state)) for path in state.rglob(".tmp-*")),
        }

    def assert_lease_path_refused(self, reason):
        for closed in (False, True):
            with self.subTest(closed=closed), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "repo"
                root.mkdir()
                state = self.make_repo(root, closed=closed)
                lease_info = state / "lease.json"
                if reason == "not-regular":
                    os.mkfifo(lease_info)
                else:
                    target = Path(directory) / "target.json"
                    target.write_bytes(b"{}")
                    lease_info.symlink_to(target)

                before = self.artifacts(state)
                self.assertEqual(before["temporary files"], [])
                for attempt in (1, 2):
                    code, output = self.invoke(root)
                    with self.subTest(attempt=attempt):
                        self.assertEqual(
                            (code, output["nextAction"], output["runId"], output["outcome"], output["reason"]),
                            (3, "abort", None, None, reason),
                        )
                        self.assertEqual(self.artifacts(state), before)

                lease_info.unlink()
                code, output = self.invoke(root)
                self.assertEqual(code, 0, output)
                self.assertTrue(output["runId"], output)
                self.assertTrue((state / "runs" / output["runId"]).is_dir())

    def test_fifo_refusal_leaves_run_state_unchanged(self):
        self.assert_lease_path_refused("not-regular")

    def test_symlink_refusal_leaves_run_state_unchanged(self):
        self.assert_lease_path_refused("symlink-component")

    def test_held_lease_preserves_owner_and_run_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = self.make_repo(root, closed=True)
            lease_info = state / "lease.json"
            owner = b'{"pid":1,"runId":"other"}'
            lease_info.write_bytes(owner)
            before = self.artifacts(state)
            with (state / "lease").open("wb") as lock, c_io.RepoRoot(root) as repo:
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    with self.assertRaisesRegex(c_run.RunRejected, "^run-in-progress$"):
                        c_run.open_run(repo, "standard", run_id="blocked-run")
                    self.assertEqual(lease_info.read_bytes(), owner)
                    self.assertEqual(self.artifacts(state), before)
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)
