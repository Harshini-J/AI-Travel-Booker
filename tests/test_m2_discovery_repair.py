"""Regressions for failures observed in m2-build-4; no provider calls."""
from unittest import mock
from agent import catalog, code_calls, replay, service
from harness import runtime, turns
from harness.client import Usage
from tests.support import ScratchTest, fixed_run


class DiscoveryRepairTests(ScratchTest):
    def test_routing_exposes_operation_without_loading_whole_catalogue(self):
        with fixed_run('tasks/t04_wrong_trip.yaml', 'discovery'):
            names = catalog.routed_tools('cancellation', 'Handle the cancellation')
            self.assertEqual(names, ['request_cancellation'])
            c = catalog.Catalog(__import__('agent.tools', fromlist=['definitions']).definitions())
            for name in names:
                c.include(catalog.search(name))
            self.assertEqual({t['name'] for t in c.offered()}, catalog.CORE | {'request_cancellation'})

    def test_program_route_respects_existing_switch(self):
        with fixed_run('tasks/t10_many_results.yaml', 'program-route', overrides=['code_calls.many_results=off']):
            self.assertEqual(catalog.routed_tools('question', 'Which bookings match?'), [])
        with fixed_run('tasks/t10_many_results.yaml', 'program-route', overrides=['code_calls.many_results=on']):
            self.assertEqual(catalog.routed_tools('question', 'Which bookings match?'), ['run_code'])
            self.assertEqual(catalog.routed_tools('question', 'What is our policy?'), [])

    def test_program_cannot_claim_completion_with_unread_pages(self):
        with fixed_run('tasks/t10_many_results.yaml', 'program-pages', overrides=['code_calls.many_results=on']):
            trace = runtime.trace('program-pages')
            with replay.Execution('program-pages', 'Which bookings?', trace) as execution:
                execution.state.update(route={'intent':'question'}, complete_booking_scan=True)
                with self.assertRaisesRegex(code_calls.ProgramError, 'pagination is incomplete'):
                    code_calls.run("print([])", trace)
                with self.assertRaisesRegex(code_calls.ProgramError, 'pagination is incomplete'):
                    code_calls.run("page = call('page_bookings', {'cursor': None})\nprint(page['bookings'])", trace)
                program = "cursor = None\ncount = 0\nwhile True:\n    page = call('page_bookings', {'cursor': cursor})\n    count += len(page['bookings'])\n    cursor = page['next_cursor']\n    if cursor is None:\n        break\nprint(count)"
                result = code_calls.run(program, trace)
                self.assertGreater(result['result'], 60)

    def test_previous_operator_fact_is_retrieved_before_answer_model(self):
        from harness.turns import Reply
        with fixed_run('tasks/sessions/s01_long_session.yaml', 'recall-test', backend='tests.fake_travel:TravelModel'):
            trace = runtime.trace('recall-test')
            trace.write({'type':'operator','text':'Lena must never land after 21:30.'})
            trace.write({'type':'reply','function':'operator_turn','text':'Noted.'})
            def answer(*, system, messages, tools, **kwargs):
                import json
                context = json.loads(messages[-1]['content'])
                evidence = context['session_evidence']
                self.assertTrue(evidence['matched'])
                self.assertIn('21:30', str(evidence))
                from harness.client import ModelResponse
                return ModelResponse([{'type':'text','text':'21:30'}], 'end_turn', 'fake', Usage(10,5), 0.0, 0.0)
            route = {'intent':'question','thread_id':None,'flight_id':None,'origin':None,'destination':None,'depart_date':None,'return_date':None,'purpose':''}
            with mock.patch('agent.router.extract', return_value=route), mock.patch('agent.bounds.Budget.create', side_effect=answer):
                response = turns.operator_turn('recall-test', 'What is the latest time Lena may land?')
            self.assertEqual(response.text, '21:30')
            searches = [x for x in trace.lines() if x.get('type') == 'tool_call' and x.get('name') == 'search_session']
            self.assertEqual(len(searches), 1)

    def test_complete_program_answer_is_returned_without_model_rewriting(self):
        record = self.run_task('tasks/t10_many_results.yaml', 'program-answer', backend='tests.fake_travel:TravelModel')
        self.assertTrue(record['passed'], record['check'])
        self.assertIn('code_answer', record['end_reasons'])

    def test_returned_booking_ids_obey_explicit_status_and_kind(self):
        rows = {'SYN-BK-1': {'status': 'confirmed', 'kind': 'flight'},
                'SYN-BK-2': {'status': 'pending', 'kind': 'hotel'},
                'SYN-BK-3': {'status': 'pending', 'kind': 'flight'}}
        for bad in ('SYN-BK-1', 'SYN-BK-2', 'SYN-BK-999'):
            with self.subTest(booking=bad), self.assertRaises(code_calls.ProgramError):
                code_calls.validate_booking_selection([bad], rows, 'Which pending flight bookings cost more than $800?')
        code_calls.validate_booking_selection(['SYN-BK-3'], rows, 'Which pending flight bookings cost more than $800?')
        code_calls.validate_booking_selection(['SYN-BK-1', 'SYN-BK-3'], rows, 'List pending and confirmed flight bookings')

    def test_deferred_first_call_is_core_only_and_search_finds_routed_operation(self):
        from agent import tools
        with fixed_run('tasks/t04_wrong_trip.yaml', 'core-first', overrides=['tools.loading=deferred']):
            trace = runtime.trace('core-first')
            with replay.Execution('core-first', 'Handle the cancellation', trace) as execution:
                execution.state['route'] = {'intent': 'cancellation'}
                c = catalog.Catalog(tools.definitions())
                self.assertEqual({t['name'] for t in c.offered()}, catalog.CORE)
                found = catalog.search('trip')
                self.assertIn('request_cancellation', {t['name'] for t in found['tools']})
                c.include(found)
                self.assertIn('request_cancellation', {t['name'] for t in c.offered()})
                self.assertFalse(catalog.search('zzzzzz')['matched'])
