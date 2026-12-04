from pathlib import Path
import yaml

from eval.report import report
from tests.support import ScratchTest


class ReportTest(ScratchTest):
    def test_real_runner_output(self):
        path = Path("tasks/launch19_changed_fare.yaml")
        task = yaml.safe_load(path.read_text())
        record = self.run_task(str(path), "report", backend="tests.fake_travel:TravelModel")
        summary = report([record], [task], 1)
        self.assertEqual(summary['strata']['unusual']['runs'], 1)
        self.assertEqual(summary['runs'][0]['scenario'], 19)
        self.assertEqual(summary['runs'][0]['step_count'], 0)
        self.assertEqual(summary['no_tool_runs'], 0)
        with self.assertRaisesRegex(ValueError, 'coverage'):
            report([record], [task, dict(task, id='missing')], 1)

        judged = dict(task, judged=True)
        with self.assertRaisesRegex(ValueError, 'judged run IDs'):
            report([record], [judged], 1)
        summary = report([record], [judged], 1, {record['run_id']: False})
        self.assertTrue(summary['runs'][0]['grounded_passed'])
        self.assertFalse(summary['runs'][0]['passed'])
        self.assertEqual(summary['overall']['pass_rate']['mean'], 0)
        failed = dict(record, check=dict(record['check'], passed=False))
        summary = report([failed], [judged], 1, {record['run_id']: True})
        self.assertFalse(summary['runs'][0]['passed'])
