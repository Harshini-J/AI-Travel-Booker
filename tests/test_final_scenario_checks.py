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
