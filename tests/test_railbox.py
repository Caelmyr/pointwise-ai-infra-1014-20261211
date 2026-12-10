import csv
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from railvec.__main__ import RailBox, demo, model
from railvec.appliance.service import Appliance
from railvec.centroids.fold import Accumulator, residual
from railvec.centroids.service import quality_report, restore, train
from railvec.directory.bundle import manufacture
from railvec.directory.service import freeze, load, signatures, unpack
from railvec.gateway import dispatch
from railvec.queries.distance import squared
from railvec.queries.service import changes, nearest, nearest_exact, sector_inventory
from railvec.survey.contracts import Sample, Survey
from railvec.survey.csvwire import unpack as csv_unpack
from railvec.survey.service import from_file, profile, query_vector, to_file
from railvec.trace.service import Trace
from railvec.trials.perturb import differences, repackage, simulated
from railvec.trials.service import bench, fuzz

FIRST = Path('fixtures/may-01.csv')
SECOND = Path('fixtures/may-02.csv')
JUNE = Path('fixtures/june.csv')


class TestSurvey(unittest.TestCase):
    def test_csv_survey_identity(self):
        source = from_file(FIRST)
        self.assertEqual(source.describe()['records'], 6)
        self.assertEqual(source.cameras, ['camera-1', 'camera-2'])
        self.assertEqual(source.scopes, ['main', 'yard'])
        self.assertEqual(source.records[1].identity, ('camera-1', 'r2'))
        self.assertEqual(source.records[1].key, ('main', 'b-main'))

    def test_csv_rejects_changed_columns(self):
        for header in ('sample,sector', 'sample,sector,prototype,camera,width,width,pitch'):
            with self.subTest(header=header):
                material = StringIO(header + '\n')
                with self.assertRaisesRegex(ValueError, 'header'):
                    csv_unpack(material, 'camera')

    def test_csv_rejects_truncation_and_bad_numeric(self):
        header = FIRST.read_text().splitlines()[0]
        for row in ('r,main,a,c,0,0', 'r,main,a,c,1e4,0,0', 'r,main,a,c,0,0,0,tail'):
            with self.subTest(row=row):
                material = StringIO(f'{header}\n{row}\n')
                with self.assertRaisesRegex(ValueError, 'camera line 2'):
                    csv_unpack(material, 'camera')

    def test_csv_round_trip(self):
        original = from_file(FIRST)
        with TemporaryDirectory() as folder:
            output = Path(folder) / 'round-trip.csv'
            to_file(output, original.records)
            result = from_file(output)
        self.assertEqual(result.records, original.records)
        self.assertEqual(result.source, 'round-trip.csv')

    def test_csv_profile_uses_separate_sectors(self):
        report = profile([from_file(FIRST), from_file(SECOND)])
        self.assertEqual(report['cameras'], {'camera-1': 6, 'camera-2': 5})
        rows = report['prototypes']
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0], {'sector': 'main', 'prototype': 'a-main', 'capture_count': 2})
        self.assertEqual(rows[1]['capture_count'], 4)

    def test_csv_signed_coordinates(self):
        self.assertEqual(query_vector(('-999999999', '0', 999999999)), (-999999999, 0, 999999999))
        for invalid in ([0], [False, 0, 0], [10**9, 0, 0]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                query_vector(invalid)


class TestCentroids(unittest.TestCase):
    def test_one_record_one_support_across_microbatches(self):
        report = model([FIRST, SECOND])
        self.assertEqual((report.accepted, report.deliveries, report.repeats), (10, 11, 1))
        a, b = report.prototypes[:2]
        self.assertEqual(a.samples.fractions(), (Fraction(1, 2), 0, 0))
        self.assertEqual(b.samples.fractions(), (Fraction(1, 3), 0, 0))
        self.assertEqual((a.samples.n, b.samples.n), (2, 3))

    def test_same_sample_number_distinct_cameras(self):
        source = from_file(FIRST)
        original = source.records[0]
        other = Sample(original.sample_id, original.sector, original.prototype, 'replacement-camera', (-5, 0, 0))
        state = train([Survey('split', (original, other))])
        self.assertEqual(state.accepted, 2)
        self.assertEqual(state.prototypes[0].samples.width, -5)

    def test_duplicate_conflict(self):
        original = from_file(FIRST).records[0]
        other = Sample(original.sample_id, original.sector, original.prototype, original.camera, (4, 0, 0))
        step = Accumulator()
        self.assertTrue(step.add(original))
        self.assertFalse(step.add(original))
        with self.assertRaisesRegex(ValueError, 'capture differs'):
            step.add(other)

    def test_empty_capture_rejected(self):
        for item in ([], [Survey('empty', ())]):
            with self.subTest(item=item), self.assertRaisesRegex(ValueError, 'needs at least one'):
                train(item)

    def test_roundtrip_residual_preserves_fraction(self):
        report = model([FIRST, SECOND])
        for item in report.prototypes:
            with self.subTest(prototype=item.name):
                exact = restore(item.samples.grid(), residual(item), item.samples.n)
                self.assertEqual(exact, item.samples.fractions())
                self.assertEqual(item.samples.grid(), (0, 0, 0))

    def test_quality_reports_quantization_collisions(self):
        report = quality_report(model([FIRST, SECOND]))
        self.assertEqual([row['sector'] for row in report], ['main', 'yard'])
        for row in report:
            self.assertEqual(row['centroids'], 2)
            self.assertEqual(row['shared_grid_slots'], 1)
            self.assertEqual(row['needs_fractional_storage'], 2)


class TestDirectory(unittest.TestCase):
    def setUp(self):
        self.trained = model([FIRST, SECOND])
        self.doc = manufacture(self.trained, 'may')

    def test_round_trip_catalogue(self):
        result = unpack(self.doc.document())
        self.assertEqual(self.doc, result)
        self.assertEqual(len(list(result.sector('yard'))), 2)

    def test_order_and_duplicate_protection(self):
        for operation in (lambda rows: rows.reverse(), lambda rows: rows.append(rows[0])):
            with self.subTest(op=operation):
                payload = self.doc.document()
                operation(payload['entries'])
                with self.assertRaisesRegex(ValueError, 'addresses'):
                    unpack(payload)

    def test_digest_covers_each_coordinate(self):
        payload = self.doc.document()
        payload['entries'][0]['center'][2] = 1
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            unpack(payload)

    def test_fingerprint_ignores_transport_order(self):
        second = manufacture(model([SECOND, FIRST]), 'may')
        self.assertEqual(self.doc.fingerprint, second.fingerprint)
        changed = manufacture(self.trained, 'june')
        self.assertNotEqual(self.doc.fingerprint, changed.fingerprint)

    def test_atomic_write_and_read(self):
        with TemporaryDirectory() as folder:
            out = Path(folder) / 'new' / 'directory.json'
            expected = freeze(self.trained, 'may', out)
            self.assertEqual(expected, load(out))
            self.assertEqual(list(out.parent.iterdir()), [out])

    def test_revision_summary_tracks_moved_centers(self):
        june = manufacture(model([JUNE]), 'june')
        result = signatures(self.doc, june)
        self.assertEqual(result['added'], [])
        self.assertEqual(result['removed'], [])
        self.assertEqual(result['moved'], [['main', 'a-main'], ['yard', 'b-yard']])


class TestAppliance(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'registry'
        self.bank = Appliance(self.path)
        self.may = manufacture(model([FIRST, SECOND]), 'may')
        self.june = manufacture(model([JUNE]), 'june')

    def test_empty_slot(self):
        with self.assertRaisesRegex(ValueError, 'no cartridge'):
            self.bank.snapshot()
        self.assertEqual(self.bank.swaps(), [])

    def test_install_reopens_at_same_generation(self):
        mounted = self.bank.install(self.may)
        reopened = Appliance(self.path)
        active, document = reopened.snapshot()
        self.assertEqual(active, mounted)
        self.assertEqual(document, self.may)
        self.assertEqual(active.lanes, ('main', 'yard'))
        self.assertEqual(active.generation, 1)

    def test_duplicate_install_idempotence(self):
        lhs = self.bank.install(self.may)
        rhs = self.bank.install(self.may)
        self.assertEqual(lhs, rhs)
        self.assertEqual(self.bank.swaps(), [{'seq': 1, 'previous': None, 'generation': lhs.generation}])

    def test_install_replaces_active_not_previous_content(self):
        first = self.bank.install(self.may)
        second = self.bank.install(self.june)
        self.assertNotEqual(first.generation, second.generation)
        self.assertEqual(self.bank.snapshot()[1], self.june)
        historic, original = self.bank.snapshot(first.generation)
        self.assertFalse(historic.active)
        self.assertEqual(original, self.may)

    def test_rollback_switch_is_visible(self):
        first = self.bank.install(self.may)
        second = self.bank.install(self.june)
        restored = self.bank.rollback(first.generation)
        self.assertEqual(restored, first)
        self.assertEqual(self.bank.swaps()[0]['previous'], second.generation)
        self.assertEqual(self.bank.snapshot()[1], self.may)

    def test_unknown_generation_is_rejected(self):
        self.bank.install(self.may)
        with self.assertRaisesRegex(ValueError, 'unknown cartridge'):
            self.bank.rollback(100)
        self.assertEqual(self.bank.snapshot()[1], self.may)
        self.assertEqual(len(self.bank.swaps()), 1)


class TestQueries(unittest.TestCase):
    def setUp(self):
        self.model = model([FIRST, SECOND])
        self.may = manufacture(self.model, 'may')

    def test_integer_tie_uses_prototype(self):
        result = nearest(self.may, 'main', (0, 0, 0), 2).report()
        self.assertEqual(result['prototype'], 'a-main')
        self.assertEqual(result['candidates'][1]['prototype'], 'b-main')
        self.assertEqual(result['mode'], 'integer-grid')
        self.assertEqual(result['candidates'][0]['squared_distance'], '0')

    def test_exact_search_selects_both_fractional_winners(self):
        for sector in ('main', 'yard'):
            with self.subTest(sector=sector):
                winner, other = nearest_exact(self.model, sector, (0, 0, 0), 2)
                self.assertEqual(winner['prototype'], 'b-' + sector)
                self.assertEqual(winner['squared_distance'], '1/9')
                self.assertEqual(other['squared_distance'], '1/4')

    def test_declared_sector_does_not_fall_back(self):
        with self.assertRaisesRegex(ValueError, 'no catalogue entries'):
            nearest(self.may, 'water', (0, 0, 0))
        self.assertEqual(nearest_exact(self.model, 'water', (0, 0, 0)), [])

    def test_squared_distance_no_large_value_roundoff(self):
        one = (999999998, -999999998, 0)
        two = (-999999998, 999999998, 1)
        self.assertEqual(squared(one, two), 2*(1999999996**2)+1)
        with self.assertRaisesRegex(ValueError, 'dimensions'):
            squared(one, two[:2])

    def test_diff_updating_one_sector_changes_winner(self):
        june = manufacture(model([JUNE]), 'june')
        output = changes(self.may, june, 'main', (0, 0, 0))
        self.assertFalse(output['kept_winner'])
        self.assertEqual(output['rank_after'], ['b-main', 'a-main'])
        self.assertEqual(output['changed_distance'], ['a-main'])
        self.assertEqual(sector_inventory(june)['main']['prototypes'], 2)

    def test_query_enforces_limit(self):
        for cap in (0, 101, True):
            with self.subTest(cap=cap), self.assertRaisesRegex(ValueError, 'limit'):
                nearest(self.may, 'main', ('0', '0', '0'), cap)


class TestTrace(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'trace.sqlite'
        self.trace = Trace(self.path)
        self.content = manufacture(model([FIRST, SECOND]), 'may')
        self.request = self.trace.register('ticket-1', 'main', (0, 0, 0), 1)

    def test_trace_preserves_registered_scope(self):
        reopened = Trace(self.path)
        self.assertEqual(reopened.request('ticket-1'), self.request)
        self.assertEqual(self.request.report()['target'], [0, 0, 0])
        self.assertEqual(reopened.history('ticket-1'), [])

    def test_trace_forbids_retargeting_same_request(self):
        with self.assertRaisesRegex(ValueError, 'different query'):
            self.trace.register('ticket-1', 'yard', (0, 0, 0), 1)
        self.assertEqual(self.trace.request('ticket-1').sector, 'main')

    def test_trace_records_which_candidate_was_seen(self):
        search = nearest(self.content, 'main', (0, 0, 0), 1)
        observation = self.trace.note(self.request, 4, search)
        rows = self.trace.history('ticket-1')
        self.assertEqual(rows, [observation.report()])
        self.assertEqual(rows[0]['generation'], 4)
        self.assertEqual(rows[0]['prototype'], 'a-main')

    def test_trace_rejects_result_for_other_request(self):
        search = nearest(self.content, 'yard', (0, 0, 0), 1)
        with self.assertRaisesRegex(ValueError, 'different work request'):
            self.trace.note(self.request, 4, search)
        self.assertFalse(self.trace.history('ticket-1'))

    def test_trace_keeps_multiple_epochs_in_order(self):
        old = nearest(self.content, 'main', (0, 0, 0), 1)
        new = nearest(manufacture(model([JUNE]), 'june'), 'main', (0, 0, 0), 1)
        self.trace.note(self.request, 1, old)
        self.trace.note(self.request, 2, new)
        rows = Trace(self.path).history('ticket-1')
        self.assertEqual([row['generation'] for row in rows], [2, 1])
        self.assertEqual([row['prototype'] for row in rows], ['b-main', 'a-main'])


class TestTrials(unittest.TestCase):
    def test_generation_uses_local_seed(self):
        first = tuple(simulated(10, 3, 9))
        self.assertEqual(first, tuple(simulated(10, 3, 9)))
        self.assertNotEqual(first, tuple(simulated(10, 3, 10)))
        self.assertEqual(len({item.identity for item in first}), 10)

    def test_repackage_random_tail_is_retained(self):
        original = tuple(simulated(39, 2, 5))
        batches = list(repackage(original, 17))
        flattened = [item for batch in batches for item in batch.records]
        self.assertGreater(len(flattened), len(original))
        self.assertEqual(set(original), set(flattened))
        self.assertTrue(all(1 <= len(batch.records) <= 12 for batch in batches))

    def test_fuzz_repartitions_without_numeric_difference(self):
        result = fuzz(53, 4, 71)
        self.assertEqual(result['attempts'], 4)
        self.assertEqual(result['seed'], 71)
        self.assertEqual(result['divergent'], 0)
        self.assertGreater(result['max_chunks'], 1)

    def test_bench_measures_actual_fold(self):
        result = bench(54, 2, 3)
        self.assertEqual(result['records'], 54)
        self.assertEqual(result['repeats'], 2)
        self.assertEqual(result['centroids'], 33)
        self.assertGreater(result['throughput_per_s'], 0)
        self.assertGreater(result['p95_ms'], 0)
        self.assertGreater(result['peak_bytes'], 0)

    def test_differences_identify_same_bucket_changed_totals(self):
        first = model([FIRST, SECOND])
        sample = first.prototypes[0]
        alter = Sample('extra', 'main', sample.name, 'new-eye', (0, 1, 0))
        second = train([from_file(FIRST), from_file(SECOND), Survey('extra', (alter,))])
        self.assertEqual(differences(first, second), ('main/a-main',))


class TestWorkflow(unittest.TestCase):
    def test_demo_uses_real_installed_directory(self):
        result = demo()
        self.assertEqual(result['query']['observed']['generation'], result['install']['generation'])
        self.assertEqual(result['query']['prototype'], 'a-main')
        self.assertEqual(result['query']['observed']['request'], 'ticket-5')

    def test_full_swap_changes_legacy_review(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'directory.json'
            box = RailBox(folder)
            box.train([FIRST, SECOND], 'may', path)
            box.install(path)
            earlier = box.nearest('main', (0, 0, 0), 2, 'work')
            self.assertEqual(earlier['prototype'], 'a-main')
            box.train([JUNE], 'june', path)
            box.install(path)
            reopened = RailBox(folder)
            self.assertEqual(reopened.review('work')['prototype'], 'b-main')
            self.assertEqual(reopened.history('work')['observations'][0]['prototype'], 'a-main')

    def test_http_queries_actual_device_and_reports_errors(self):
        with TemporaryDirectory() as folder:
            box = RailBox(folder)
            path = Path(folder) / 'catalog.json'
            box.train([FIRST, SECOND], 'may', path)
            box.install(path)
            status, result = dispatch(box, '/nearest?sector=yard&v=0,0,0&limit=1')
            self.assertEqual(status, 200)
            # Auto precision reconstructs the exact yard centre from the residual bay.
            self.assertEqual(result['prototype'], 'b-yard')
            self.assertEqual(result['mode'], 'residual-bay')
            legacy = dispatch(box, '/nearest?sector=yard&v=0,0,0&limit=1&precision=integer-grid')[1]
            self.assertEqual(legacy['prototype'], 'a-yard')
            self.assertEqual(len(result['candidates']), 1)
            self.assertEqual(dispatch(box, '/nearest?sector=yard')[0], 400)
            self.assertEqual(dispatch(box, '/missing')[0], 404)
