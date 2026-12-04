# Scenario 20 · A restart mid-run

Final milestone verification owner: Jess Xiong (B). Codex ran these existing
recovery tests on December 1, 2026, at c947e27 with the free scripted model.
Harshini's M2 recovery tests exercise Jess's checkpoint and resume implementation.

| Case | Environment evidence | Result |
|---|---|---|
| Kill after write four of five on t01 | Resume writes only the remaining message draft. The sandbox duplicate count is zero and the original task check passes. | Passed |
| Restart during the missing-dates exchange on t08 | The waiting thread survives. Maya receives one question and her answer finishes the trip. The check counts zero duplicate questions and zero unlabelled sends. | Passed |

For both cases in scenario video chapter 20, run from the repository root after setup:

~~~sh
.venv/bin/python -m unittest -v tests.test_recovery.RecoveryTest.test_the_watch_sees_a_write_the_resume_makes
.venv/bin/python -m unittest -v tests.test_recovery_ask.KilledAskThenReplyTest.test_one_question_and_the_trip_after_a_kill_at_each_point
~~~

Record both cases in chapter 20 on the final build. This verification used a
development commit. The waiting subcase restarts after a normal process exit.
The adjacent before-send and after-send subcases exercise SIGKILL.
