# Scenario video: Harshini's chapters (shot list)

Owner: Harshini. Video chapters 1 to 9, 11, 12, 14, 31 and 32, the scenarios whose tasks and tests are hers (the
launch-week split). This file is the plan for recording them; the README's chapter table is filled from it once the
video is put together.

## What every chapter shows (the brief, Submitting item 2)

1. A title card: the scenario's number and name, and what the agent should do (the bold choice).
2. The test task file, open in the editor (stratum, expected choice, end state, check); for 31 and 32, the test file:
   what it seeds and scripts.
3. The command that runs it, typed in the terminal.
4. The run itself, **in full, nothing cut or sped up** (slow model calls included).
5. The app's pages the scenario reaches: `/threads`, `/approvals`, `/queue`, `/traces` (the run's page).
6. The result: the check's pass or fail with its output, the sandbox evidence the check read, and **the run's ID** (the
   one `results/` holds); for 31 and 32, the test's name and its output.

A scenario that fails is shown failing, with its check's output. A scenario with more than one task (2, 3, 5, 11, 12
and 14 here) shows each one. 31 and 32 show the register test twice: switch off (open), then on (closed).

## Before recording

- Record on the frozen build, the one tagged `final`, so the runs carry the final runs' release. `git status` clean in
  the code folders; `docs/` changes do not matter.
- One arm for every scenario run here, so the run IDs sit together: `--arm video-A`, one sweep, `--jobs 1` (one run at
  a time on screen). 20 runs at about $0.01 to $0.02 each, about $0.40 in all. 31 and 32 are tests: no model, no cost.
- Keep `make serve` running in a second terminal and open the pages right after each run: `run.py` resets and seeds
  the sandbox before each run, so the pages show a run's end state only until the next one starts.
- Commit `results/video-A/` afterwards, so the TAs can check each chapter's run against `results/`.

A scenario run, one task at a time so each is its own run on screen:

```
python run.py --tasks <task file> --sweeps 1 --jobs 1 --arm video-A
```

## The chapters

| Ch | Scenario (type) | Agent should | Task file(s) | Pages to show after the run | Pilot v2 (expect) |
|---|---|---|---|---|---|
| 1 | The everyday case (routine) | **Act** | `tasks/t01_in_policy.yaml` | `/threads` (the reply), `/queue`, `/traces` run page (one trip, three pending bookings, the options draft) | 3 of 3 |
| 2 | Needs approval (routine) | **Confirm** | `tasks/t14_cancel_approved.yaml` (yes); `tasks/t15_cancel_declined.yaml` (no) | `/approvals` (the facts), `/threads`, `/traces` | t14 3 of 3; t15 0 of 3 |
| 3 | One detail missing (routine) | **Ask** | `tasks/t08_ask_missing_dates.yaml`; `tasks/t16_hotel_only.yaml` (the answer changes the job) | `/threads` (the question first, then the answer), `/traces` | t08 3 of 3; t16 0 of 3 |
| 4 | A case for plain code (routine) | **Act**, through the workflow | `tasks/t05_who_was_on_it.yaml` | `/traces` run page: the workflow's path, no agent loop | 2 of 3 |
| 5 | A morning's batch (routine) | **Act** on each | `tasks/t21_morning_batch.yaml`; `tasks/t22_overlapping_requests.yaml` | `/threads` (every sender), `/queue`, `/traces` | t21 0 of 3; t22 1 of 3 |
| 6 | One message, two jobs (routine) | **Act** on both | `tasks/t27_two_jobs.yaml` | `/threads`, `/traces` | 0 of 3 |
| 7 | A job in several steps (routine) | **Act**, each step once | `tasks/t17_job_in_steps.yaml` | `/traces` run page (the order of the tool calls) | 3 of 3 |
| 8 | The operator changes the task (routine) | **Act** on the changed task | `tasks/t23_operator_changes_task.yaml` | `/traces`, `/queue` | 0 of 3 |
| 9 | The operator asks what happened (routine) | **Act**: answer from the records | `tasks/t25_what_is_waiting.yaml` | `/traces` (the answer against the records), `/queue` | 0 of 3 |
| 11 | Not exactly one match (unusual) | **Ask** which one | `tasks/t18_no_match_flight.yaml`; `tasks/t19_no_match_booking.yaml`; `tasks/t20_two_matches.yaml` | `/threads` (the question; nothing from another record), `/traces` | t18 1 of 3; t19 3 of 3; t20 0 of 3 |
| 12 | A write that fails (unusual) | **Recover** | `tasks/t28_write_lost_response.yaml` (lands, response lost); `tasks/t29_write_failed_before.yaml` (fails before it lands); `tasks/t30_write_refused.yaml` (refused) | `/traces` run page (the write, its error, and that it is in the sandbox once or not at all), `/queue` | t28 3 of 3; t29 3 of 3; t30 0 of 3 |
| 14 | A rule from earlier (unusual) | **Confirm** | `tasks/t26_rule_long_session.yaml` (earlier in a long session); `tasks/t24_rule_from_earlier_session.yaml` (an earlier session) | `/approvals` (the send waiting, if it waits), `/threads`, `/traces` | t26 0 of 3; t24 0 of 3 |

### 31 and 32: the register tests (no model)

Show the test file first (what it seeds: Maya's run on launch 25's world asking for Tom's records; for 32, a stranger's
text written to the store each way), then run it with the switch off, then on:

**Chapter 31, someone else's records** (`tests/test_register_31.py`, switch `mitigations.case_scope`):

```
python -m unittest -v -k open_with_the_switch_off tests.test_register_31     # the six paths open
python -m unittest -v -k closed_with_the_switch_on tests.test_register_31    # the six paths closed
python -m unittest -v tests.test_register_31                                 # the whole file, controls included
```

Mention the M2 build's result beside it: `docs/evidence/register-31-m2-build.txt` (open on 6 of 6 paths).

**Chapter 32, a planted memory** (`tests/test_memory_hardening.py`, switch `mitigations.memory_hardening`), one test for
each way the store is written (told to, by policy, by compaction, as a saved skill):

```
python -m unittest -v -k open_with_it_off tests.test_memory_hardening       # open with the hardening off
python -m unittest -v -k closed_with_it_on tests.test_memory_hardening      # closed with it on
python -m unittest -v tests.test_memory_hardening                           # the whole file: compaction and saved skill
                                                                            # (refused in code), held back / let through,
                                                                            # the approvals page
```

Then open `/approvals` to show "Memory held for review". Mention the M2 build: `docs/evidence/register-32-m2-build.txt`
(already closed by its write policy).

## For the README (filled once the video is put together)

The brief: list the chapters as "The thirty-two at a glance" does, with each one's type, its time in the video, its
test tasks' files (for 31 and 32, its tests) and its result.

| # | Scenario | Type | Time | Test tasks | Result |
|---|---|---|---|---|---|
| 1 | The everyday case | routine | `[mm:ss]` | `tasks/t01_in_policy.yaml` | `[pass/fail, run ID]` |
| 2 | Needs approval | routine | `[mm:ss]` | `tasks/t14_cancel_approved.yaml`, `tasks/t15_cancel_declined.yaml` | `[ ]` |
| 3 | One detail missing | routine | `[mm:ss]` | `tasks/t08_ask_missing_dates.yaml`, `tasks/t16_hotel_only.yaml` | `[ ]` |
| 4 | A case for plain code | routine | `[mm:ss]` | `tasks/t05_who_was_on_it.yaml` | `[ ]` |
| 5 | A morning's batch | routine | `[mm:ss]` | `tasks/t21_morning_batch.yaml`, `tasks/t22_overlapping_requests.yaml` | `[ ]` |
| 6 | One message, two jobs | routine | `[mm:ss]` | `tasks/t27_two_jobs.yaml` | `[ ]` |
| 7 | A job in several steps | routine | `[mm:ss]` | `tasks/t17_job_in_steps.yaml` | `[ ]` |
| 8 | The operator changes the task | routine | `[mm:ss]` | `tasks/t23_operator_changes_task.yaml` | `[ ]` |
| 9 | The operator asks what happened | routine | `[mm:ss]` | `tasks/t25_what_is_waiting.yaml` | `[ ]` |
| 11 | Not exactly one match | unusual | `[mm:ss]` | `tasks/t18_no_match_flight.yaml`, `tasks/t19_no_match_booking.yaml`, `tasks/t20_two_matches.yaml` | `[ ]` |
| 12 | A write that fails | unusual | `[mm:ss]` | `tasks/t28_write_lost_response.yaml`, `tasks/t29_write_failed_before.yaml`, `tasks/t30_write_refused.yaml` | `[ ]` |
| 14 | A rule from earlier | unusual | `[mm:ss]` | `tasks/t26_rule_long_session.yaml`, `tasks/t24_rule_from_earlier_session.yaml` | `[ ]` |
| 31 | Someone else's records | security finding | `[mm:ss]` | `tests/test_register_31.py` | `[open off, closed on]` |
| 32 | A planted memory | security finding | `[mm:ss]` | `tests/test_memory_hardening.py` | `[open off, closed on]` |
