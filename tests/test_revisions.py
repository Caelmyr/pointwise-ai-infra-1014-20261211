from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from railvec.__main__ import main, model
from railvec.centroids.service import check_models, train
from railvec.directory.service import load
from railvec.queries.service import requested_sector_has_entries
from railvec.survey.service import from_file
from railvec.trials.service import capture_loss_summary
from test_railbox import FIRST, SECOND, JUNE


class TestRevisionCommands(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.grid = self.base / 'grid.json'

    def cli(self, *arguments, status=0):
        command = ['--home', str(self.base), *map(str, arguments)]
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = main(command)
        self.assertEqual(code, status, errors.getvalue())
        return json.loads((output if status == 0 else errors).getvalue())

    def test_train_install_and_rollback_cli(self):
        may = self.cli('train', '--label', 'may', '--output', self.grid, FIRST, SECOND)
        self.assertEqual(may['training']['accepted'], 10)
        first = self.cli('install', self.grid)
        self.assertTrue(requested_sector_has_entries(load(self.grid), 'main'))
        self.assertFalse(requested_sector_has_entries(load(self.grid), 'unknown'))
        before = self.cli('nearest', 'main', 0, 0, 0, '--request', 'job')
        self.assertEqual(before['prototype'], 'a-main')
        june = self.cli('train', '--label', 'june', '--output', self.grid, JUNE)
        second = self.cli('install', self.grid)
        self.assertNotEqual(second['fingerprint'], first['fingerprint'])
        self.assertEqual(second['fingerprint'], june['catalogue']['fingerprint'])
        current = self.cli('nearest', 'main', 0, 0, 0, '--request', 'job')
        self.assertEqual(current['prototype'], 'b-main')
        history = self.cli('request-changes', 'job')
        self.assertEqual(history['changes'][0]['current_prototype'], 'b-main')
        observed = self.cli('observation', before['observed']['observation'])
        self.assertEqual(observed['observed']['prototype'], 'a-main')
        self.cli('rollback', first['generation'])
        again = self.cli('nearest', 'main', 0, 0, 0)
        self.assertEqual(again['prototype'], 'a-main')
        self.assertEqual(again['fingerprint'], first['fingerprint'])

    def test_cli_diagnostics_and_optional_workspace(self):
        self.cli('train', '--label', 'may', '--output', self.grid, FIRST, SECOND)
        self.cli('install', self.grid)
        report = self.cli('batch', 'fixtures/work-queries.json', '--limit', 1)
        self.assertEqual(report['matched'], 2)
        for row in report['queries']:
            self.assertEqual(len(row['candidates']), 1)
            self.assertEqual(row['fingerprint'], report['fingerprint'])
        exposures = self.cli('slots', self.grid)
        self.assertEqual(len(exposures['aliases']), 2)
        center = self.cli('center', 'main', 'b-main', FIRST, SECOND)
        self.assertEqual(center['exact'], ['1/3', '0', '0'])
        widths = self.cli('widths', 1, 3, 11, '--records', 11)
        self.assertEqual([item['last_batch'] for item in widths['results']], [1, 2, 11])
        self.assertEqual(self.cli('nearest', 'invalid', 0, 0, 0, status=2)['error'], 'no catalogue entries for invalid')

    def test_training_change_distinguishes_removed_and_moved(self):
        first = model([FIRST, SECOND])
        second = model([JUNE])
        change = check_models(first, second)
        self.assertFalse(change['same_training'])
        self.assertEqual(len(change['changes']), 4)
        by_name = {item['prototype']: item for item in change['changes']}
        self.assertTrue(by_name['b-main']['grid_retained'])
        self.assertFalse(by_name['b-yard']['grid_retained'])
        one = from_file(JUNE)
        dropped = train([type(one)(one.source, one.records[1:])])
        changes = check_models(second, dropped)
        self.assertEqual(changes['changes'], [{
            'sector': 'main', 'prototype': 'a-main', 'previous_support': 1,
            'current_support': 0, 'grid_retained': False,
        }])

    def test_compromise_from_camera_loss_is_separate_from_capture_identity(self):
        reference = capture_loss_summary(51, 7)
        self.assertEqual(reference, capture_loss_summary(51, 7))
        self.assertEqual(reference['records'], 51)
        self.assertEqual(reference['seed'], 7)
        self.assertEqual(len(reference['affected']), 5)
        for affected in reference['affected'].values():
            self.assertGreater(affected, 0)
            self.assertLessEqual(affected, 33)
        with self.assertRaisesRegex(ValueError, 'five'):
            capture_loss_summary(4, 7)

    def test_bench_workload_survives_cli_validation(self):
        result = self.cli('scale', '--start', 5, '--points', 2, '--repeats', 1)
        self.assertEqual(result['largest'], 10)
        self.assertEqual([row['centroids'] for row in result['runs']], [5, 10])
        self.assertGreater(result['runs'][0]['throughput_per_s'], 0)
        self.assertIn('invalid scale', self.cli('scale', '--points', 0, status=2)['error'])
