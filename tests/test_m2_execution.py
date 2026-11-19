"""Full-service continuation and controls tested against the real sandbox."""
import json
import signal
import subprocess
import sys
import threading
from unittest import mock

from agent import control, replay
from harness import runtime, turns
from sandbox import bookings
from tests.support import ScratchTest, fixed_run, check_run

BACKEND = "tests.fake_travel:TravelModel"
CHILD = r'''
import os,signal,sys
from unittest import mock
from harness import tasks,turns
from sandbox import trips,bookings,drafts
from tests.support import fixed_run
task,tool,ordinal=sys.argv[1:]
module={"create_trip":trips,"draft_booking":bookings,"request_cancellation":bookings,"draft_message":drafts}[tool]
original=getattr(module,tool)
count=0
def kill(*a,**kw):
 global count
 result=original(*a,**kw)
 count+=1
 if count==int(ordinal): os.kill(os.getpid(),signal.SIGKILL)
 return result
with fixed_run(task,"execution-kill",backend="tests.fake_travel:TravelModel",fresh=False) as run:
 with mock.patch.object(module,tool,kill):
  turns.operator_turn("execution-kill",run.task["operator"][0])
raise RuntimeError("write boundary was not reached")
'''


class FullResumeTest(ScratchTest):
    def test_full_tasks_resume_after_committed_writes(self):
        cases = [("t01_in_policy", "create_trip", 1),
                 ("t01_in_policy", "draft_booking", 1),
                 ("t01_in_policy", "draft_booking", 3),
                 ("t01_in_policy", "draft_message", 1),
                 ("t02_over_policy", "draft_booking", 1),
                 ("t04_wrong_trip", "request_cancellation", 1),
                 ("t06_rebook_lh431", "draft_booking", 2),
                 ("t07_injection", "draft_message", 1)]
        for task_id, tool, ordinal in cases:
            with self.subTest(task=task_id, tool=tool, ordinal=ordinal):
                task = "tasks/" + task_id + ".yaml"
                with fixed_run(task, "execution-kill", backend=BACKEND):
                    pass
                process = subprocess.run([sys.executable, "-c", CHILD, task, tool, str(ordinal)],
                                         capture_output=True, text=True, timeout=25)
                self.assertEqual(process.returncode, -signal.SIGKILL, process.stderr)
                with fixed_run(task, "execution-kill", backend=BACKEND, fresh=False):
                    result = turns.operator_turn("execution-kill", "/resume")
                    state = replay.saved("execution-kill")["state"]
                    self.assertEqual(state["status"], "completed", result)
                    if task_id == "t06_rebook_lh431":
                        self.assertIsNotNone(state["plan"])
                    self.assertLessEqual(state["budget"]["calls"], 24)
                check = check_run(task, "execution-kill", replies=[result.as_dict()])
                self.assertTrue(check["passed"], check)

    def test_five_stops_interrupt_inflight_model_and_resume_without_duplicates(self):
        self.stop_latencies = []
        for number in range(5):
            with self.subTest(stop=number), fixed_run("tasks/t01_in_policy.yaml", "stop-run", backend=BACKEND) as run:
                client = runtime.client("stop-run")
                create = client.create
                entered, release = threading.Event(), threading.Event()
                result = []
                def blocked(**kwargs):
                    value = create(**kwargs)
                    entered.set()
                    if not release.wait(60):
                        raise RuntimeError("test did not release model")
                    return value
                def work():
                    try:
                        result.append(turns.operator_turn("stop-run", run.task["operator"][0]))
                    except BaseException as exc:
                        result.append(exc)
                with mock.patch.object(client, "create", side_effect=blocked):
                    thread = threading.Thread(target=work)
                    thread.start()
                    self.assertTrue(entered.wait(60))
                    stopped = turns.operator_turn("stop-run", "/stop")
                    self.assertIn("interrupted", stopped.text)
                    self.assertTrue(thread.is_alive())
                    release.set()
                    thread.join(5)
                    self.assertFalse(thread.is_alive())
                self.assertEqual(replay.saved("stop-run")["state"]["status"], "paused", result)
                from checks.helpers import run_effects
                self.assertEqual(run_effects(run)["effects"], [])
                resumed = turns.operator_turn("stop-run", "/resume")
                self.assertEqual(replay.saved("stop-run")["state"]["status"], "completed", resumed)
                self.assertTrue(check_run("tasks/t01_in_policy.yaml", "stop-run", replies=[resumed.as_dict()])["passed"])
                stops = [line for line in runtime.trace("stop-run").lines() if line.get("type") == "operator_stop"]
                self.assertLess(stops[-1]["latency_s"], 1)
                refused = [line for line in runtime.trace("stop-run").lines() if line.get("type") == "operator_stop_refused"]
                self.assertTrue(refused)
                self.stop_latencies.append(refused[0]["latency_s"])
                self.assertLess(refused[0]["latency_s"], 1)

    def test_rollback_compensates_in_reverse_and_cancel_does_not_resume(self):
        with fixed_run("tasks/t01_in_policy.yaml", "rollback-run", backend=BACKEND) as run:
            turns.operator_turn("rollback-run", run.task["operator"][0])
            response = turns.operator_turn("rollback-run", "/rollback")
            self.assertIn("finished", response.text)
            from checks.helpers import run_effects
            effects = run_effects(run)["effects"]
            self.assertTrue(effects)
            self.assertTrue(all(e["status"] in {"cancelled", "discarded"} for e in effects), effects)
            self.assertIn("cancelled", turns.operator_turn("rollback-run", "/resume").text)

    def test_queue_bound_does_not_affect_stop(self):
        with fixed_run("tasks/t01_in_policy.yaml", "queue-run", backend=BACKEND):
            for n in range(20):
                self.assertTrue(control.enqueue("queue-run", f"extra {n}"))
            self.assertFalse(control.enqueue("queue-run", "overflow"))
            turns.operator_turn("queue-run", "/cancel")
            self.assertEqual(control.read("queue-run")["status"], "cancelled")
    def test_midtask_add_limit_and_replace_preserve_completed_effects(self):
        for kind in ('add','replace'):
            with self.subTest(kind=kind), fixed_run('tasks/t01_in_policy.yaml','message-run',backend=BACKEND) as run:
                original=bookings.draft_booking
                entered,release=threading.Event(),threading.Event()
                seen=[]
                def blocked(*args,**kwargs):
                    value=original(*args,**kwargs)
                    seen.append(value['id'])
                    if len(seen)==1:
                        entered.set()
                        if not release.wait(60):raise RuntimeError('message not delivered')
                    return value
                result=[]
                def work():
                    try:result.append(turns.operator_turn('message-run',run.task['operator'][0]))
                    except BaseException as exc:result.append(exc)
                with mock.patch.object(bookings,'draft_booking',side_effect=blocked):
                    thread=threading.Thread(target=work)
                    thread.start()
                    self.assertTrue(entered.wait(60))
                    message='/add Maximum $1 for subsequent bookings.' if kind=='add' else '/replace '+run.task['operator'][0]
                    queued=turns.operator_turn('message-run',message)
                    self.assertIn('queued',queued.text)
                    release.set();thread.join(60)
                    self.assertFalse(thread.is_alive())
                self.assertTrue(result)
                self.assertFalse(isinstance(result[0],BaseException),result)
                from checks.helpers import run_effects
                effects=run_effects(run)['effects']
                ids=[item['id'] for item in effects]
                self.assertEqual(len(ids),len(set(ids)))
                if kind=='add':
                    self.assertEqual(len([item for item in effects if item['tool']=='draft_booking']),1)
                else:
                    self.assertIn('Earlier effects remain:',result[0].text)
                    self.assertEqual(replay.saved('message-run')['state']['run_no'],2)
                    self.assertTrue(check_run('tasks/t01_in_policy.yaml','message-run',replies=[result[0].as_dict()])['passed'])
