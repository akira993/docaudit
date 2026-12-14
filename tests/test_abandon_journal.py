"""CLI abandonment when a running audit's journal is missing or a symlink."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skills.audit.engine import c_check, c_engine, c_run, cli

from .fixtures import init_repo
from .test_c_engine import _deps


class AbandonJournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_repo(self.root)
        self.state = self.root / c_run.STATE_REL
        self.record = self.state / "run-open.json"

        original = c_run._open_mutex
        calls = 0

        def fail_second(fd):
            nonlocal calls
            calls += 1
            if calls == 2:
                run_id = json.loads(self.record.read_text(encoding="utf-8"))["runId"]
                raise c_run.RunRejected("mutex-timeout", run_id)
            return original(fd)

        with mock.patch.object(c_run, "_open_mutex", side_effect=fail_second):
            code, output = self.invoke("audit", "--full")
        self.assertEqual(calls, 2)
        self.assertEqual((code, output["reason"]), (4, "mutex-timeout"))
        self.run_id = output["runId"]
        record = json.loads(self.record.read_text(encoding="utf-8"))
        self.assertEqual((record["state"], record["runId"]), ("running", self.run_id))
        self.journal = self.state / "runs" / self.run_id / "journal.jsonl"

    def invoke(self, *args):
        stdout = io.StringIO()
        runtime = _deps(adapters={"L-PROJECT": c_check.adapter})
        with contextlib.redirect_stdout(stdout), mock.patch.object(c_engine, "production", return_value=runtime):
            code = cli.main([*args, "--repo-root", str(self.root)])
        return code, json.loads(stdout.getvalue().splitlines()[-1])

    def test_missing_journal_can_be_abandoned_and_audited_again(self):
        self.journal.rename(self.journal.with_suffix(".saved"))
        code, output = self.invoke("resume", self.run_id, "--abandon")
        self.assertEqual(
            (code, output["reason"], output["runId"], output["outcome"]),
            (0, "abandoned", self.run_id, "undecided"),
        )
        record = json.loads(self.record.read_text(encoding="utf-8"))
        self.assertEqual((record["state"], record["runId"]), ("closed", self.run_id))
        code, output = self.invoke("audit", "--full")
        self.assertEqual(code, 0, output)

    def test_symlink_journal_refuses_abandonment(self):
        saved = self.journal.rename(self.journal.with_suffix(".saved"))
        self.journal.symlink_to(saved.name)
        code, output = self.invoke("resume", self.run_id, "--abandon")
        self.assertEqual(
            (code, output["reason"], output["runId"]),
            (4, "symlink-component", None),
        )
