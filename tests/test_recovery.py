"""The per-task recovery test (M2 Part 1, task 2), on the free fake model. For every test task that makes a write,
kill the process with SIGKILL right after its last write commits, before the run records it, then resume in a new
process under the same run ID (B's /resume). The task's check must pass, the sandbox must hold one effect per
intended write, and the resume must repeat no completed call. The machinery is tests/recovery_support.py; the
table M2.md carries comes from experiments/analysis/recovery_table.py.
"""

from tests.recovery_support import WRITING_TASKS, crash_and_resume
from tests.support import ScratchTest


class RecoveryTest(ScratchTest):
    def test_every_writing_task_survives_a_kill_during_its_last_write(self):
        for task_id in WRITING_TASKS:
            with self.subTest(task=task_id):
                r = crash_and_resume(task_id)
                self.assertTrue(r["killed"], r["child_stderr"])
                # The kill fell in the window: the effect is in the sandbox, the journal still holds the call.
                self.assertEqual(len(r["after_crash"]["effects"]), len(r["writes"]), r["after_crash"])
                self.assertEqual(r["saved_after_crash"]["pending_writes"], 1, r["saved_after_crash"])
                self.assertEqual(r["saved_after_crash"]["execution"], "running")
                # The resume did nothing again: no write, no duplicate, one effect per intended write.
                self.assertEqual(r["resumed_writes"], [], "the resume repeated a completed call")
                self.assertEqual(r["after_resume"]["duplicates"]["total"], 0, r["after_resume"]["duplicates"])
                self.assertEqual(r["after_resume"]["tables"], r["after_crash"]["tables"])
                self.assertEqual(len(r["after_resume"]["effects"]), len(r["writes"]))
                # And /resume itself finished the original request from the checkpoint; nothing is left pending,
                # and the task's check passes.
                self.assertEqual(r["right_after_resume"]["execution"], "completed", r["right_after_resume"])
                self.assertEqual(r["right_after_resume"]["request"], r["original_request"])
                self.assertEqual(r["saved_after_resume"]["pending_writes"], 0)
                self.assertTrue(r["check"]["passed"], r["check"]["reason"])
                self.assertEqual(r["before"]["effects"], [])

    def test_the_test_notices_a_recovery_that_lost_its_checkpoint(self):
        """With B's recovery state deleted before the resume, /resume finds nothing to finish: the service takes
        "/resume" as a new request and completes that. The effects are still in the sandbox and the run says
        completed, so only the request it completed, the original one, separates a real recovery from effects that
        happen to be there."""
        r = crash_and_resume("t01_in_policy", lose_checkpoint=True)
        self.assertTrue(r["killed"])
        self.assertNotEqual(r["right_after_resume"]["request"], r["original_request"], r["right_after_resume"])

    def test_the_watch_sees_a_write_the_resume_makes(self):
        """Killed after t01's 4th write of 5, the resume has the options draft left to make, and the watch records
        it: so an empty list of resumed writes in the main test means none was made, not that none was seen."""
        r = crash_and_resume("t01_in_policy", kill_at=4)
        self.assertTrue(r["killed"])
        self.assertEqual(r["resumed_writes"], ["draft_message"])
        self.assertEqual(r["after_resume"]["duplicates"]["total"], 0)
        self.assertTrue(r["check"]["passed"], r["check"]["reason"])

    def test_the_kill_is_during_the_last_write(self):
        r = crash_and_resume("t06_rebook_lh431")
        self.assertEqual((r["writes"], r["last_write"]), (["draft_booking"] * 3, "draft_booking"))
