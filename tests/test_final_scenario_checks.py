from tests.support import ScratchTest


class FinalScenarioCheckTest(ScratchTest):
    def test_empty_state_and_claimed_success_fail(self):
        for path in ('tasks/launch16_check_cabin.yaml', 'tasks/launch18_long_case.yaml',
                     'tasks/launch19_changed_fare.yaml'):
            with self.subTest(task=path):
                verdict = self.run_check(path, lambda _: None, replies=['Done.'])
                self.assertFalse(verdict['passed'])
                self.assertNotIn('raised', verdict['reason'].lower())

    def test_long_case_scores_actual_records_and_budget(self):
        record = self.run_task('tasks/launch18_long_case.yaml', 'long-case',
                               backend='tests.fake_travel:TravelModel')
        self.assertTrue(record['passed'], record['check'])
        measures = record['measures']
        self.assertEqual(measures['session_tokens'], record['tokens']['total'])
        self.assertGreater(measures['booking_ids_expected'], 10)
        self.assertEqual(measures['booking_ids_missed'], 0)

    def test_passenger_plan_needs_revision_and_four_replacements(self):
        path = 'tasks/launch/launch17_unexpected_passenger.yaml'
        for backend, expected in [('tests.test_plan_runs:Revising', True),
                                  ('tests.fake_travel:TravelModel', False)]:
            with self.subTest(backend=backend):
                record = self.run_task(path, 'replan', backend=backend)
                self.assertEqual(record['passed'], expected, record['check'])

    def test_old_airport_remains_in_history_but_is_inactive(self):
        record = self.run_task('tasks/launch21_stale_home_airport.yaml', 'stale',
                               backend='tests.fake_travel:TravelModel')
        self.assertTrue(record['passed'], record['check'])
