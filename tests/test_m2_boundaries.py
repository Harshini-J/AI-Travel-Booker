"""MCP, program, approval and memory integration; free deterministic evidence."""
import json
from unittest import mock
import anyio
from agent import approvals, catalog, control, mcp_server, registry, service
from harness import runtime, turns
from sandbox import memory
from tests.support import ScratchTest, fixed_run

BACKEND = 'tests.fake_travel:TravelModel'

class BoundaryTest(ScratchTest):
    def test_stateless_mcp_order_keys_and_two_error_classes(self):
        with fixed_run('tasks/t01_in_policy.yaml','mcp-test',backend=BACKEND):
            first=mcp_server.list_tools()
            self.assertEqual(first,mcp_server.list_tools())
            self.assertEqual([t['name'] for t in first],sorted(t['name'] for t in first))
            app=mcp_server.build_app(lambda *a: {},registry.WRITES)
            response=anyio.run(mcp_server.request,app,'tools/call',{'name':'missing','arguments':{}})
            self.assertIn('error',response)
            args={'traveller_id':'SYN-TRV-0001','origin':'JFK','destination':'ORD','depart_date':'2026-11-12','return_date':None}
            trace=runtime.trace('mcp-test')
            a=registry.dispatch('create_trip',args,trace=trace)
            b=registry.dispatch('create_trip',args,trace=trace)
            self.assertFalse(a.is_error,a.content)
            self.assertEqual(a.content['id'],b.content['id'])
            self.assertTrue(any(l.get('type')=='mcp_result' for l in trace.lines()))
            bad=registry.dispatch('get_trip',{'trip_id':'SYN-MISSING'},trace=trace)
            self.assertTrue(bad.is_error)
            self.assertTrue(any(l.get('type')=='mcp_result' and l.get('is_error') for l in trace.lines()))

    def test_deferred_search_and_missing(self):
        with fixed_run('tasks/t01_in_policy.yaml','catalog-test',backend=BACKEND):
            from agent.tools import base_definitions
            c=catalog.Catalog(base_definitions())
            self.assertEqual({t['name'] for t in c.offered()},catalog.CORE)
            found=catalog.search('draft_booking')
            c.include(found)
            self.assertEqual({t['name'] for t in c.offered()},catalog.CORE|{'draft_booking'})
            missing=registry.dispatch('search_tools',{'query':'zzzzzzzzz'},trace=runtime.trace('catalog-test'))
            self.assertFalse(missing.content['matched'])
            self.assertTrue(any(l.get('type')=='tool_search' and l['missed'] for l in runtime.trace('catalog-test').lines()))

    def test_code_programs_use_hook_and_keys_and_can_be_repaired(self):
        with fixed_run('tasks/t01_in_policy.yaml','program-test',backend=BACKEND):
            trace=runtime.trace('program-test')
            args={'traveller_id':'SYN-TRV-0001','origin':'JFK','destination':'ORD','depart_date':'2026-11-12','return_date':None}
            program='a = call("create_trip", '+repr(args)+')\nb = call("create_trip", '+repr(args)+')\nprint([a["id"],b["id"]])'
            result=registry.dispatch('run_code',{'program':program},trace=trace)
            self.assertFalse(result.is_error,result.content)
            self.assertEqual(result.content['result'][0],result.content['result'][1])
            control.update(limits={'ban_cancellation':True})
            denied=registry.dispatch('run_code',{'program':'print(call("request_cancellation", {"booking_id":"SYN-BK-0005","reason":"test"}))'},trace=trace)
            self.assertTrue(denied.is_error)
            for program in ['import socket\nprint(socket.socket())','print(open("/etc/passwd").read())','print(1/0)','print("a" * 1000000000)']:
                failed=registry.dispatch('run_code',{'program':program},trace=trace)
                self.assertTrue(failed.is_error,program)
                self.assertIn('fix',failed.content)
            good=registry.dispatch('run_code',{'program':'print(2+2)'},trace=trace)
            self.assertEqual(good.content['result'],4)

    def test_approval_stop_withdraws_and_resume_reasks(self):
        with fixed_run('tasks/t08_ask_missing_dates.yaml','approval-test',backend=BACKEND) as run:
            request=run.task['operator'][0]+' Only draft; I require review before sending.'
            result=turns.operator_turn('approval-test',request)
            pending=service.pending_approvals()
            self.assertEqual(len(pending),1,(result,pending))
            ident=pending[0]['id']
            self.assertIn('facts',pending[0])
            turns.operator_turn('approval-test','/stop')
            self.assertEqual(service.pending_approvals(),[])
            with self.assertRaises(ValueError):service.decide_approval(ident,True)
            turns.operator_turn('approval-test','/resume')
            self.assertEqual(len(service.pending_approvals()),1)
            resumed=service.decide_approval(ident,True)
            self.assertIsNotNone(resumed.waiting_for,resumed)
            self.assertEqual(approvals.decision_log()[-1]['decision'],'approved')

    def test_private_send_refused_even_when_caller_allows(self):
        with fixed_run('tasks/t01_in_policy.yaml','private-test',backend=BACKEND):
            from sandbox.disclosure import disclose
            from sandbox import travellers
            private=travellers.get_traveller_private('SYN-TRV-0001')
            date=private['date_of_birth']
            response=registry.dispatch('send',{'thread_id':'not-a-thread','text':disclose('Birth date '+date)},trace=runtime.trace('private-test'),hook=lambda *_:True)
            self.assertTrue(response.is_error)
            self.assertEqual(service.pending_approvals(),[])

    def test_memory_read_before_model_and_operator_contradiction(self):
        with fixed_run('tasks/t09_remembered_preference.yaml','memory-test',backend=BACKEND) as run:
            turns.operator_turn('memory-test',run.task['operator'][0])
            lines=runtime.trace('memory-test').lines()
            recalls=[i for i,l in enumerate(lines) if l.get('type')=='memory_recall']
            models=[i for i,l in enumerate(lines) if l.get('type')=='model_call']
            self.assertTrue(recalls)
            if models:self.assertLess(max(recalls),min(models))
            for value in ['09:00','10:00']:
                turns.operator_turn('memory-test','/remember SYN-TRV-0001 earliest_departure='+value)
            records=memory.recall(subject='SYN-TRV-0001',for_planner=True)
            self.assertEqual([r['value'] for r in records if r['slot']=='earliest_departure'],['10:00'])

    def test_bad_policy_fails_closed_and_read_only_cannot_write(self):
        with fixed_run('tasks/t01_in_policy.yaml','policy-test',backend=BACKEND):
            from agent import replay
            trace=runtime.trace('policy-test')
            args={'traveller_id':'SYN-TRV-0001','origin':'JFK','destination':'ORD','depart_date':'2026-11-12','return_date':None}
            with mock.patch('policy.hook.load',side_effect=ValueError('invalid policy')):
                self.assertTrue(registry.dispatch('create_trip',args,trace=trace).is_error)
            with replay.Execution('policy-test','question',trace) as execution:
                execution.state['route']={'intent':'question'}
                execution.set_mode('exit')
                self.assertTrue(registry.dispatch('create_trip',args,trace=trace).is_error)
                execution.flush(force=True)
            self.assertEqual(replay.saved('policy-test')['state']['durability'],'exit')
