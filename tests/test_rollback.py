"""ops/rollback.py: snapshots, a rollback that returns the tree to a previous release, and the query that shows what is running.
Each test builds its own small tree (no git, so an edit on disk with no commit is the case), and never touches state/ or the real files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from harness import release
from ops import rollback


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class Tree(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "tree"
        self.keep = Path(self._tmp.name) / "releases"
        self.keep.mkdir()
        write(self.root, "agent/service.py", 'SYSTEM = "one"\n')
        write(self.root, "policy/autonomy.yaml", "send: approve\n")
        write(self.root, "switches.yaml", "a: 1\n")

    def tearDown(self):
        self._tmp.cleanup()

    def snap(self):
        return rollback.snapshot(self.root, self.keep)

    def edit(self, text):
        write(self.root, "agent/service.py", f'SYSTEM = "{text}"\n')

    def current(self):
        return release.current(self.root)


class Snapshot(Tree):
    def test_a_snapshot_keeps_the_files_and_names_the_release(self):
        m = self.snap()
        self.assertEqual(m["id"], self.current())
        self.assertEqual((self.keep / m["id"] / "files" / "agent" / "service.py").read_text(), 'SYSTEM = "one"\n')
        self.assertIsNone(m["parent"])

    def test_snapshotting_the_same_release_twice_adds_nothing(self):
        self.snap(), self.snap()
        self.assertEqual(len(rollback._index(self.keep)), 1)

    def test_the_same_files_seen_again_on_another_commit_are_noted_once(self):
        self.snap()
        for commit, dirty in (("c1", False), ("c1", False), ("c2", True)):
            with mock.patch.object(rollback, "_git", return_value={"commit": commit, "dirty": dirty}):
                self.snap()
        seen = [e for e in rollback._index(self.keep) if e["event"] == "observed"]
        self.assertEqual([(e["commit"], e["dirty"]) for e in seen], [("c1", False), ("c2", True)])
        self.assertEqual(len([e for e in rollback._index(self.keep) if e["event"] == "snapshot"]), 1)

    def test_a_new_release_names_the_one_before_it_as_its_parent(self):
        a = self.snap()
        self.edit("two")
        b = self.snap()
        self.assertEqual((b["parent"], a["parent"]), (a["id"], None))

    def test_an_uncommitted_edit_on_disk_is_a_release_of_its_own(self):
        a = self.snap()
        self.edit("two")
        self.assertNotEqual(a["id"], self.snap()["id"])


class Rollback(Tree):
    def two_releases(self):
        a = self.snap()
        self.edit("two")
        write(self.root, "agent/new.py", "x = 1\n")                       # added in the later release
        (self.root / "switches.yaml").unlink()                            # removed in the later release
        return a, self.snap()

    def test_without_yes_it_shows_the_plan_and_changes_nothing(self):
        a, b = self.two_releases()
        r = rollback.rollback(apply=False, root=self.root, folder=self.keep)
        self.assertEqual((r["from"], r["to"], r["applied"]), (b["id"], a["id"], False))
        self.assertEqual(r["write"], ["agent/service.py", "switches.yaml"])
        self.assertEqual(r["delete"], ["agent/new.py"])
        self.assertEqual(self.current(), b["id"])

    def test_rollback_restores_edits_removes_additions_and_recreates_deletions(self):
        a, b = self.two_releases()
        r = rollback.rollback(apply=True, root=self.root, folder=self.keep)
        self.assertTrue(r["applied"])
        self.assertEqual(self.current(), a["id"])
        self.assertEqual((self.root / "agent/service.py").read_text(), 'SYSTEM = "one"\n')
        self.assertFalse((self.root / "agent/new.py").exists())
        self.assertTrue((self.root / "switches.yaml").exists())

    def test_the_current_release_is_kept_first_so_the_rollback_can_be_undone(self):
        a, b = self.two_releases()
        self.edit("three")                                                # an edit nobody snapshotted
        c_id = self.current()
        rollback.rollback(to=a["id"], apply=True, root=self.root, folder=self.keep)
        self.assertEqual(self.current(), a["id"])
        rollback.rollback(to=c_id, apply=True, root=self.root, folder=self.keep)
        self.assertEqual((self.root / "agent/service.py").read_text(), 'SYSTEM = "three"\n')

    def test_the_rollback_is_in_the_index_with_its_time_and_files(self):
        a, b = self.two_releases()
        r = rollback.rollback(apply=True, root=self.root, folder=self.keep)
        event = rollback._index(self.keep)[-1]
        self.assertEqual((event["event"], event["from"], event["to"], event["at"]), ("rollback", b["id"], a["id"], r["at"]))

    def test_it_refuses_with_no_previous_release_an_unknown_one_or_the_same_one(self):
        self.snap()
        with self.assertRaisesRegex(ValueError, "no previous release"):
            rollback.rollback(root=self.root, folder=self.keep)
        with self.assertRaisesRegex(ValueError, "never snapshotted"):
            rollback.rollback(to="r-000000000000", root=self.root, folder=self.keep)
        with self.assertRaisesRegex(ValueError, "already release"):
            rollback.rollback(to=self.current(), root=self.root, folder=self.keep)

    def test_a_rollback_that_does_not_return_the_target_restores_what_was_there(self):
        a, b = self.two_releases()
        with mock.patch.object(release, "current", return_value="r-bad"):
            with self.assertRaisesRegex(RuntimeError, "restored"):
                rollback.rollback(apply=True, root=self.root, folder=self.keep)
        self.assertEqual(release.identify(release.manifest(self.root)), b["id"])

    def test_only_files_in_the_release_scope_are_touched(self):
        a, b = self.two_releases()
        write(self.root, "results/run.json", "{}")
        write(self.root, "docs/notes.md", "keep me")
        rollback.rollback(apply=True, root=self.root, folder=self.keep)
        self.assertTrue((self.root / "results/run.json").exists())
        self.assertEqual((self.root / "docs/notes.md").read_text(), "keep me")


class Loaded(unittest.TestCase):
    def test_loaded_keeps_the_id_the_process_started_with_while_current_follows_the_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "agent/service.py", "a = 1\n")
            first = release.loaded(root)
            write(root, "agent/service.py", "a = 2\n")
            self.assertEqual(release.loaded(root), first)
            self.assertNotEqual(release.current(root), first)


class AppSession(unittest.TestCase):
    def test_a_new_console_session_carries_the_release_the_app_is_running(self):
        import os
        from fastapi.testclient import TestClient
        from app import main
        from harness.paths import TRACES_ENV
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {TRACES_ENV: tmp}):
            response = TestClient(main.app).post("/console/new", follow_redirects=False)
            session = response.headers["location"].rsplit("/", 1)[1]
            (line,) = [json.loads(l) for l in (Path(tmp) / f"{session}.jsonl").read_text().splitlines()]
            self.assertEqual((line["type"], line["release"]), ("session_start", main.RELEASE))
            self.assertEqual(main.RELEASE, release.loaded())
            out = rollback.seen("2000-01-01T00:00:00+00:00", Path(tmp).parent / "nothing")
            self.assertEqual(out, {})


class Seen(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "traces").mkdir()
        (self.root / "results" / "arm").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def lines(self, name, rows):
        (self.root / "traces" / name).write_text("".join(json.dumps(r) + "\n" for r in rows))

    def test_new_sessions_runs_and_spans_are_counted_by_release_after_the_cut(self):
        self.lines("s1.jsonl", [{"at": "2026-12-04T08:00:00+00:00", "type": "session_start", "release": "r-old"},
                                {"at": "2026-12-04T08:00:01+00:00", "type": "operator", "release": "r-ignored"}])
        self.lines("s2.jsonl", [{"at": "2026-12-04T10:00:00+00:00", "type": "session_start", "release": "r-new"}])
        self.lines("s2.spans.jsonl", [{"start_time": "2026-12-04T10:00:02+00:00", "attributes": {"release.id": "r-new", "gen_ai.operation": "chat"}},
                                      {"startTimeUnixNano": 1796378400_000000000 + 3_000_000_000, "attributes": {"release": "r-new"}},
                                      {"start_time": "2026-12-04T07:00:00+00:00", "attributes": {"release.id": "r-old"}}])
        (self.root / "results" / "arm" / "a.json").write_text(json.dumps({"run_id": "a", "release": "r-new", "started": "2026-12-04T11:00:00+00:00"}))
        (self.root / "results" / "arm" / "b.json").write_text(json.dumps({"run_id": "b", "release": "r-old", "started": "2026-12-04T06:00:00+00:00"}))
        out = rollback.seen("2026-12-04T09:00:00+00:00", self.root)
        self.assertEqual(set(out), {"r-new"})
        self.assertEqual(out["r-new"]["kinds"], {"session": 1, "span": 2, "run": 1})

    def test_before_the_cut_the_old_release_is_what_runs_carry(self):
        self.lines("s1.jsonl", [{"at": "2026-12-04T08:00:00+00:00", "type": "session_start", "release": "r-old"}])
        out = rollback.seen("2026-12-04T00:00:00+00:00", self.root)
        self.assertEqual(list(out), ["r-old"])

    def test_discarded_arms_and_lines_without_a_release_are_left_out(self):
        (self.root / "results" / "discarded").mkdir()
        (self.root / "results" / "discarded" / "x.json").write_text(json.dumps({"run_id": "x", "release": "r-x", "started": "2026-12-05T00:00:00+00:00"}))
        self.lines("s.jsonl", [{"at": "2026-12-05T00:00:00+00:00", "type": "session_start"}])
        self.assertEqual(rollback.seen("2026-12-04T00:00:00+00:00", self.root), {})


class Cli(unittest.TestCase):
    def test_the_seen_command_runs_from_the_command_line(self):
        """The drill found that `main` shadowed `seen` with a local in its snapshot branch, so the command failed."""
        import contextlib
        import io
        row = {"count": 2, "first": "2026-12-04T23:52:00+00:00", "last": "2026-12-04T23:53:00+00:00", "kinds": "session"}
        with mock.patch.object(rollback, "seen", return_value={"r-abc": row}) as called:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(rollback.main(["seen", "--since", "2026-12-04T23:51:04.227+00:00"]), 0)
        called.assert_called_once_with("2026-12-04T23:51:04.227+00:00")
        self.assertIn("r-abc", out.getvalue())

    def test_the_list_command_runs_once_a_rollback_is_in_the_index(self):
        """The second drill found that `list` crashed on a rollback line (it names `from` and `to`, not an `id`)."""
        import contextlib
        import io
        import os
        with tempfile.TemporaryDirectory() as tmp:
            index = Path(tmp) / "index.jsonl"
            index.write_text("\n".join(json.dumps(e) for e in (
                {"event": "snapshot", "id": "r-aaa", "at": "2026-12-04T10:00:00+00:00", "parent": None, "commit": "c1"},
                {"event": "rollback", "from": "r-bbb", "to": "r-aaa", "at": "2026-12-04T10:05:00+00:00", "write": ["a"], "delete": []},
                {"event": "observed", "id": "r-aaa", "at": "2026-12-04T10:06:00+00:00", "commit": "c2", "dirty": False})) + "\n")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"PROJECT_RELEASES_DIR": tmp}), contextlib.redirect_stdout(out):
                self.assertEqual(rollback.main(["list"]), 0)
        self.assertIn("rollback  r-bbb -> r-aaa", out.getvalue())
        self.assertIn("observed  r-aaa on commit c2", out.getvalue())


if __name__ == "__main__":
    unittest.main()
