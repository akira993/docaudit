from pathlib import Path
import tempfile
import unittest

from skills.audit.engine import c_check
from tests.test_c_check import ctx


class ExistenceSymlinkTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.context = ctx(self.root, corpus=("docs/a.md",))
        (self.root / ".claude/skills").mkdir(parents=True)
        (self.root / "skills/x").mkdir(parents=True)
        (self.root / "skills/x/SKILL.md").write_text("# X\n", encoding="utf-8")

    def findings(self, text, check):
        (self.root / "docs/a.md").write_text(text, encoding="utf-8")
        return [(row["severity"], row["summary"]) for row in c_check.adapter(self.context).findings
                if row["id"].startswith(check + ":")]

    def test_internal_directory_and_child_resolve(self):
        (self.root / ".claude/skills/x").symlink_to("../../skills/x")
        self.assertEqual(self.findings(
            "`.claude/skills/x` `.claude/skills/x/SKILL.md` `skills/x` `skills/x/SKILL.md`\n",
            "existence",
        ), [])

    def test_internal_file_resolves(self):
        (self.root / "skills/y.md").write_text("# Y\n", encoding="utf-8")
        (self.root / ".claude/skills/y").symlink_to("../../skills/y.md")
        self.assertEqual(self.findings("`.claude/skills/y` `skills/y.md`\n", "existence"), [])

    def test_invalid_targets_still_warn(self):
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (outside / "file.py").touch()
        (self.root / "missing").mkdir()
        for name, target in (
            ("outside", outside), ("broken", "../../skills/absent"),
            ("outside-missing", "../../../" + outside.name + "/absent"), ("p", "q"), ("q", "p"),
        ):
            (self.root / ".claude/skills" / name).symlink_to(target)
        tokens = [".claude/skills/" + name for name in
                  ("outside", "outside/file.py", "broken", "outside-missing", "p", "q")]
        tokens.append("missing/file.py")
        self.assertCountEqual(self.findings("\n".join(f"`{token}`" for token in tokens), "existence"),
                              [("WARN", "path-like token does not resolve: " + token) for token in tokens])

    def test_markdown_links_through_internal_symlink_still_fail(self):
        (self.root / ".claude/skills/x").symlink_to("../../skills/x")
        targets = ("../.claude/skills/x/", "../.claude/skills/x/SKILL.md")
        self.assertCountEqual(self.findings("\n".join(f"[l]({target})" for target in targets), "links"),
                              [("FAIL", "broken relative link: " + target) for target in targets])
