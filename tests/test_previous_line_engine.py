"""Check previous judgement comparisons in reports from consecutive engine runs."""

import tempfile
import unittest
from pathlib import Path

from tests.fixtures import init_repo
from tests.test_c_engine import _deps, _engine


class PreviousLineEngineTests(unittest.TestCase):
    def _check_previous_lines(self, changed_path, replacement, expected_contents):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_repo(root)
            first = _engine().run(root, full=True, profile="standard", deps=_deps())
            self.assertEqual((first["outcome"], first["exitCode"]), ("CONSISTENT", 0), first)

            (root / changed_path).write_text(replacement, encoding="utf-8")
            second = _engine().run(root, full=True, profile="standard", deps=_deps())
            self.assertEqual((second["outcome"], second["exitCode"]), ("CONSISTENT", 0), second)

            lines = (root / second["reportPath"]).read_text(encoding="utf-8").splitlines()
            previous_prefix = f"  - 前回 {first['runId']}（2026-01-01）の判定は PASS。"
            for path, content in expected_contents.items():
                with self.subTest(path=path):
                    previous_lines = [
                        lines[index + 1]
                        for index, line in enumerate(lines[:-1])
                        if line.startswith(f"- {path}: PASS ")
                    ]
                    self.assertEqual(len(previous_lines), 1, previous_lines)
                    previous = previous_lines[0]
                    self.assertTrue(previous.startswith(previous_prefix), previous)
                    self.assertIn(f"中身は{content}、変更一覧は違う。", previous)

    def test_document_edit_changes_only_its_content_comparison(self):
        self._check_previous_lines(
            "docs/a.md", "# A revised\n", {"docs/a.md": "違う", "docs/b.md": "同じ"},
        )

    def test_source_edit_changes_both_change_set_comparisons(self):
        self._check_previous_lines(
            "src/app.py", "VALUE = 2\n", {"docs/a.md": "同じ", "docs/b.md": "同じ"},
        )
