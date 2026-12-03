"""The release identifier: it changes when a file a release can change changes, on disk
and with nothing committed, and not otherwise."""

import tempfile
import unittest
from pathlib import Path

from harness import release


def make_tree(root: Path) -> None:
    (root / "agent").mkdir()
    (root / "agent" / "service.py").write_text('SYSTEM = "You assist."\n')
    (root / "agent" / "__pycache__").mkdir()
    (root / "agent" / "__pycache__" / "service.cpython-312.pyc").write_bytes(b"one")
    (root / "policy").mkdir()
    (root / "policy" / "autonomy.yaml").write_text("send: approve\n")
    (root / "switches.yaml").write_text("control: {}\n")
    (root / "settings.yaml").write_text("model: m\n")
    for name in ("tasks", "checks", "tests", "eval", "results", "docs"):
        (root / name).mkdir()
        (root / name / "x.txt").write_text("one")


class ReleaseId(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        make_tree(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_same_tree_same_id(self):
        first = release.current(self.root)
        self.assertRegex(first, r"^r-[0-9a-f]{12}$")
        self.assertEqual(first, release.current(self.root))

    def test_one_byte_prompt_edit_changes_it(self):
        before = release.current(self.root)
        (self.root / "agent" / "service.py").write_text('SYSTEM = "You assist!"\n')
        self.assertNotEqual(before, release.current(self.root))

    def test_policy_switch_and_settings_edits_change_it(self):
        seen = {release.current(self.root)}
        for name, text in (("policy/autonomy.yaml", "send: auto\n"), ("switches.yaml", "control: {a: 1}\n"),
                           ("settings.yaml", "model: n\n")):
            (self.root / name).write_text(text)
            seen.add(release.current(self.root))
        self.assertEqual(len(seen), 4)

    def test_new_and_removed_files_change_it(self):
        before = release.current(self.root)
        added = self.root / "agent" / "extra.py"
        added.write_text("")
        self.assertNotEqual(before, release.current(self.root))
        added.unlink()
        self.assertEqual(before, release.current(self.root))

    def test_a_rename_changes_it(self):
        before = release.current(self.root)
        (self.root / "agent" / "service.py").rename(self.root / "agent" / "service2.py")
        self.assertNotEqual(before, release.current(self.root))

    def test_what_a_release_does_not_change_leaves_it_alone(self):
        before = release.current(self.root)
        for name in ("tasks", "checks", "tests", "eval", "results", "docs"):
            (self.root / name / "x.txt").write_text("two")
            (self.root / name / "new.txt").write_text("new")
        (self.root / "agent" / "__pycache__" / "service.cpython-312.pyc").write_bytes(b"two")
        self.assertEqual(before, release.current(self.root))

    def test_manifest_names_the_changed_file(self):
        old = release.manifest(self.root)
        (self.root / "policy" / "autonomy.yaml").write_text("send: auto\n")
        self.assertEqual(release.changed(old, release.manifest(self.root)), ["policy/autonomy.yaml"])

    def test_the_real_tree_has_an_id_and_the_files_that_matter(self):
        files = release.manifest()
        for must in ("agent/service.py", "policy/hook.py", "policy/autonomy.yaml", "switches.yaml", "settings.yaml"):
            self.assertIn(must, files)
        self.assertFalse([f for f in files if f.startswith(("tests/", "tasks/", "checks/", "results/"))])
        self.assertRegex(release.current(), r"^r-[0-9a-f]{12}$")


if __name__ == "__main__":
    unittest.main()
