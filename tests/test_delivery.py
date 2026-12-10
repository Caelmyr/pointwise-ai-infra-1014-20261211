from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
import unittest

from railvec.__main__ import RailBox, model
from railvec.centroids.service import check_models, inspect_center, train
from railvec.directory.service import distinct_generations, freeze, load, review_catalogue
from railvec.queries.service import batch_search, candidate_margin, check_grid_recall, nearest, replay_generation
from railvec.survey.service import camera_support, from_file, split_export
from railvec.trials.service import camera_loss, scaled_bench, width_grid
from test_railbox import FIRST, SECOND, JUNE


class TestCaptureHandoff(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.box = RailBox(self.home)
        self.may = self.home / 'may.catalogue.json'
        self.june = self.home / 'june.catalogue.json'

    def make_catalogues(self):
        self.box.train([FIRST, SECOND], 'may', self.may)
        self.box.train([JUNE], 'june', self.june)

    def test_repartition_creates_usable_tail_file(self):
        initial = from_file(FIRST)
        packdir = self.home / 'repacked'
        observed = split_export(initial, 4, packdir)
        self.assertEqual(observed['source'], FIRST.name)
        wide, tail = observed['deliveries']
        self.assertEqual(wide['capture_count'], 4)
        self.assertEqual(wide['sectors'], ['main', 'yard'])
        self.assertEqual(tail['capture_count'], 2)
        self.assertEqual(tail['first_offset'], 4)
        self.assertEqual(tail['sectors'], ['yard'])
        width = from_file(packdir / wide['file'])
        last = from_file(packdir / tail['file'])
        self.assertEqual(width.records + last.records, initial.records)
        rebuilt = train([last, from_file(SECOND), width])
        self.assertEqual(check_models(model([FIRST, SECOND]), rebuilt), {'same_training': True, 'changes': []})
        with self.assertRaisesRegex(ValueError, 'already exists'):
            split_export(initial, 4, packdir)

    def test_camera_support_excludes_redelivery(self):
        earlier, later = from_file(FIRST), from_file(SECOND)
        self.assertEqual(camera_support([earlier, later], 'main'), {'camera-1': 5})
        self.assertEqual(camera_support([earlier, earlier, later], 'yard'), {'camera-2': 5})
        self.assertEqual(camera_support([earlier, later], 'empty'), {})

    def test_residual_audit_exposes_nonzero_center_under_alias(self):
        weighted = model([FIRST, SECOND])
        baseline = inspect_center(weighted, 'main', 'b-main')
        self.assertEqual(baseline['grid'], [0, 0, 0])
        self.assertEqual(baseline['records'], 3)
        self.assertEqual(baseline['exact'], ['1/3', '0', '0'])
        self.assertEqual(baseline['residual_numerator'], [1, 0, 0])
        self.assertEqual(baseline['residual_denominator'], 3)
        with self.assertRaisesRegex(ValueError, 'unknown training prototype'):
            inspect_center(weighted, 'yard', 'b-main')

    def test_extension_preserves_digest_lookup_for_same_contents(self):
        self.make_catalogues()
        alias = self.home / 'same.calibration.json'
        freeze(model([SECOND, FIRST]), 'may', alias)
        records = distinct_generations([self.may, self.june, alias])
        self.assertEqual(set(records.values()), {'may', 'june'})
        self.assertEqual(len(records), 2)
        self.assertEqual(load(self.may).fingerprint, load(alias).fingerprint)
        self.assertNotEqual(load(self.may).fingerprint, load(self.june).fingerprint)

    def test_directory_aliases_cover_each_affected_sector(self):
        self.make_catalogues()
        report = review_catalogue(load(self.may))
        self.assertEqual(report['entry_count'], 4)
        self.assertEqual(set(report['sectors']), {'main', 'yard'})
        self.assertEqual(report['sectors']['yard']['minimum_training'], 2)
        self.assertEqual(report['sectors']['yard']['training_total'], 5)
        self.assertEqual([row['sector'] for row in report['aliases']], ['main', 'yard'])
        self.assertEqual(report['aliases'][0]['coordinates'], [0, 0, 0])
        self.assertEqual(report['aliases'][1]['prototypes'], ['a-yard', 'b-yard'])
        self.assertEqual(report['aliases'][0]['total_training_support'], 5)
        self.assertEqual(review_catalogue(load(self.june))['aliases'], [])

    def test_quantized_batch_is_bound_to_one_generation(self):
        self.make_catalogues()
        first = self.box.install(self.may)
        queries = Path('fixtures/work-queries.json')
        result = self.box.batch(queries, 2)
        self.assertEqual(result['generation'], first['generation'])
        old, new = result['queries']
        self.assertEqual(old['fingerprint'], new['fingerprint'])
        self.assertEqual(old['prototype'], 'a-main')
        # yard is served from the residual bay, so it already resolves exactly.
        self.assertEqual(new['prototype'], 'b-yard')
        self.assertEqual(new['mode'], 'residual-bay')
        legacy = self.box.batch(queries, 2, 'integer-grid')['queries']
        self.assertEqual([row['prototype'] for row in legacy], ['a-main', 'a-yard'])
        second = self.box.install(self.june)
        reopened = RailBox(self.home)
        current = reopened.batch(queries, 2)
        self.assertEqual(current['generation'], second['generation'])
        self.assertEqual(current['queries'][0]['prototype'], 'b-main')
        self.assertEqual(current['queries'][1]['prototype'], 'a-yard')

    def test_recall_audit_distinguishes_win_and_top_two(self):
        self.make_catalogues()
        exact = model([FIRST, SECOND])
        rational = inspect_center(exact, 'main', 'a-main')['exact'][0]
        self.assertEqual(Fraction(rational), Fraction(1, 2))
        directory = load(self.may)
        requests = json.loads(Path('fixtures/work-queries.json').read_text())
        high = check_grid_recall(exact, directory, requests, 2)
        low = check_grid_recall(exact, directory, requests, 1)
        self.assertEqual([row['expected'] for row in high['mismatches']], ['b-main', 'b-yard'])
        self.assertEqual([row['served'] for row in high['mismatches']], ['a-main', 'a-yard'])
        self.assertTrue(all(row['within_returned'] for row in high['mismatches']))
        self.assertFalse(any(row['within_returned'] for row in low['mismatches']))
        with self.assertRaisesRegex(ValueError, 'invalid batch row'):
            batch_search(directory, [{}], 1)

    def test_margins_are_measured_in_selected_directory(self):
        self.make_catalogues()
        first = load(self.may)
        second = load(self.june)
        may_search = nearest(first, 'main', (0, 0, 0), 2)
        june_search = nearest(second, 'main', (0, 0, 0), 2)
        self.assertTrue(candidate_margin(may_search)['name_breaks_tie'])
        self.assertEqual(candidate_margin(may_search)['squared_margin'], '0')
        self.assertFalse(candidate_margin(june_search)['name_breaks_tie'])
        self.assertEqual(candidate_margin(june_search)['squared_margin'], '81')
        one_match = nearest(first, 'main', (0, 0, 0), 1)
        self.assertIsNone(candidate_margin(one_match))

    def test_activation_ledger_lists_all_engagements(self):
        self.make_catalogues()
        one = self.box.install(self.may)
        two = self.box.install(self.june)
        self.box.rollback(one['generation'])
        reopened = RailBox(self.home)
        full = reopened.cartridges(1, 2)
        self.assertEqual([row['active'] for row in full['page']], [True, False])
        self.assertEqual([row['generation'] for row in full['page']], [one['generation'], two['generation']])
        first, second = full['engagements']
        self.assertEqual(first['engagements'], 2)
        self.assertEqual(first['first_engagement'], 1)
        self.assertEqual(first['last_engagement'], 3)
        self.assertEqual(second['engagements'], 1)
        self.assertEqual(reopened.cartridges(two['generation'], 1)['page'], [full['page'][1]])
        self.assertEqual(reopened.device.engaged(one['generation']), [{'seq': 1, 'previous': None}, {'seq': 3, 'previous': 2}])

    def test_observation_and_replay_include_historical_scope(self):
        self.make_catalogues()
        first = self.box.install(self.may)
        original = self.box.nearest('main', (0, 0, 0), 2, 'rail-ticket')
        self.box.install(self.june)
        current = self.box.nearest('main', (0, 0, 0), 2, 'rail-ticket')
        reopened = RailBox(self.home)
        old_id = original['observed']['observation']
        new_id = current['observed']['observation']
        earlier = reopened.observation(old_id)
        self.assertEqual(earlier['observed']['generation'], first['generation'])
        self.assertEqual(earlier['query']['target'], [0, 0, 0])
        report = reopened.trace.compare_observations(old_id, new_id)
        self.assertFalse(report['same_generation'])
        self.assertFalse(report['same_prototype'])
        altered, = reopened.request_changes('rail-ticket')['changes']
        self.assertEqual(altered['previous_prototype'], 'a-main')
        self.assertEqual(altered['current_prototype'], 'b-main')
        self.assertEqual(reopened.trace.counts(), [{'request': 'rail-ticket', 'observations': 2, 'generations': 2}])
        _, historical_content = reopened.device.snapshot(first['generation'])
        replay = replay_generation(historical_content, reopened.trace.request('rail-ticket'))
        self.assertEqual(replay['winner'], 'a-main')
        self.assertEqual(replay['fingerprint'], first['fingerprint'])
        self.assertEqual(replay['margin']['runner_up'], 'b-main')

    def test_trials_measure_tail_and_camera_sensitivity(self):
        series = scaled_bench(6, 3, 1)
        self.assertEqual(series['largest'], 24)
        self.assertEqual([sample['records'] for sample in series['runs']], [6, 12, 24])
        self.assertTrue(all(sample['peak_memory_per_record'] > 0 for sample in series['runs']))
        variations = width_grid(29, [1, 5, 30], 3)['results']
        self.assertEqual([row['batches'] for row in variations], [29, 6, 1])
        self.assertEqual([row['last_batch'] for row in variations], [1, 4, 29])
        self.assertTrue(all(not row['different'] for row in variations))
        failures = camera_loss(33, 17)
        self.assertEqual(set(failures), {f'cam-{index}' for index in range(5)})
        self.assertTrue(all(failures.values()))
