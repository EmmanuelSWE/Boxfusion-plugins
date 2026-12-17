"""Unit tests for prep_check.py. Run: python -m unittest test_prep_check (from this folder)."""
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import prep_check as pc

LONG_FUNCTION_LINES = pc.MAX_FUNCTION_LINES + 5
BACKSLASH = chr(92)


def levels(findings):
    """Sorted levels of a findings list, for compact assertions."""
    return sorted(f.level for f in findings)


class FrontmatterTests(unittest.TestCase):
    """read_frontmatter handles plain and folded values."""

    def test_folded_description_is_joined(self):
        meta = pc.read_frontmatter("---\nname: demo\ndescription: >\n  First line\n  second line\n---\nbody")
        self.assertEqual(meta, {"name": "demo", "description": "First line second line"})

    def test_missing_block_returns_none(self):
        self.assertIsNone(pc.read_frontmatter("no front matter"))


class PersonalDataTests(unittest.TestCase):
    """line_findings flags real personal data and ignores placeholders."""

    def test_real_user_path_is_an_error(self):
        self.assertEqual(levels(pc.line_findings("f:1", f"see C:{BACKSLASH}Users{BACKSLASH}bob{BACKSLASH}notes", [], "")), ["ERROR"])
        self.assertEqual(levels(pc.line_findings("f:1", "open /" + "home/bob/x", [], "")), ["ERROR"])

    def test_placeholder_path_is_fine(self):
        line = f"C:{BACKSLASH}Users{BACKSLASH}<you>{BACKSLASH}x and /home/<user>/y and C:{BACKSLASH}Users{BACKSLASH}you{BACKSLASH}z"
        self.assertEqual(pc.line_findings("f:1", line, [], ""), [])

    def test_email_rules(self):
        self.assertEqual(levels(pc.line_findings("f:1", "mail bob" + "@corp.com", [], "")), ["ERROR"])
        self.assertEqual(pc.line_findings("f:1", "qa@example.invalid and noreply@anthropic.com", [], ""), [])

    def test_env_var_url_login_is_not_an_email(self):
        self.assertEqual(pc.line_findings("f:1", "https://$AZURE_DEVOPS_PAT@dev.azure.com/org", [], ""), [])

    def test_dated_note_and_name_are_warnings(self):
        self.assertEqual(levels(pc.line_findings("f:1", "(Tested " + "2026-12-10: it failed)", [], "")), ["WARN"])
        self.assertEqual(levels(pc.line_findings("f:1", "written by Alice", ["alice"], "")), ["WARN"])

    def test_secret_is_an_error(self):
        self.assertEqual(levels(pc.line_findings("f:1", "password" + ' = "hunter2"', [], "")), ["ERROR"])


class FolderChecks(unittest.TestCase):
    """Structure, stray files and Python size on a throwaway skill folder."""

    def make_skill(self, root, name="demo", body="body"):
        folder = Path(root) / name
        folder.mkdir()
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Use when testing.\n---\n{body}\n", encoding="utf-8")
        return folder

    def test_clean_skill_has_no_findings(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(pc.check_structure(self.make_skill(root)), [])

    def test_name_mismatch_and_broken_link_are_errors(self):
        with tempfile.TemporaryDirectory() as root:
            folder = self.make_skill(root, body="[x](missing.md)")
            (folder / "SKILL.md").write_text(
                "---\nname: other\ndescription: Use when testing.\n---\n[x](missing.md)\n", encoding="utf-8")
            self.assertEqual(levels(pc.check_structure(folder)), ["ERROR", "ERROR"])

    def test_links_inside_code_are_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            fenced = self.make_skill(root, body="```\n[x](./sample/page)\n```")
            self.assertEqual(pc.check_structure(fenced), [])
        with tempfile.TemporaryDirectory() as root:
            inline = self.make_skill(root, body="e.g. `[x](./sample/page)` in a wiki")
            self.assertEqual(pc.check_structure(inline), [])

    def test_stray_files_are_errors(self):
        with tempfile.TemporaryDirectory() as root:
            folder = self.make_skill(root)
            (folder / "vault.local.json").write_text("{}", encoding="utf-8")
            (folder / "old.bak").write_text("", encoding="utf-8")
            self.assertEqual(len(pc.check_stray(folder)), 2)

    def test_function_over_the_ceiling_is_an_error(self):
        with tempfile.TemporaryDirectory() as root:
            folder = self.make_skill(root)
            body = "\n".join("    x = 1" for _ in range(LONG_FUNCTION_LINES))
            (folder / "big.py").write_text(f"def big():\n{body}\n", encoding="utf-8")
            self.assertEqual(levels(pc.check_python(folder)), ["ERROR"])

    def test_syntax_error_is_reported(self):
        with tempfile.TemporaryDirectory() as root:
            folder = self.make_skill(root)
            (folder / "bad.py").write_text("def (:\n", encoding="utf-8")
            self.assertEqual(levels(pc.check_python(folder)), ["ERROR"])


class OutsideGitTests(unittest.TestCase):
    """Behaviour when the folder is not a git repo."""

    def test_scratch_stops_with_a_clear_message_and_makes_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "scratch"
            args = pc.parse_args(["scratch", "--skill-repo", root, "--dir", str(target)])
            with self.assertRaises(SystemExit) as caught:
                pc.run_scratch(args)
            self.assertIn("not a git repo", str(caught.exception))
            self.assertFalse(target.exists())

    def test_check_says_git_rules_were_skipped(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / "demo"
            folder.mkdir()
            (folder / "SKILL.md").write_text("---\nname: demo\ndescription: Use when testing.\n---\nbody\n", encoding="utf-8")
            args = pc.parse_args(["check", str(folder)])
            out = StringIO()
            with redirect_stdout(out):
                code = pc.run_check(args)
            self.assertEqual(code, 0)
            self.assertIn("SKIPPED", out.getvalue())


if __name__ == "__main__":
    unittest.main()
