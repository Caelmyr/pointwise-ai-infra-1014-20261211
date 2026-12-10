import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory, mkdtemp
import unittest

from railvec.__main__ import RailBox, main, model
from railvec.centroids.service import train
from railvec.directory.bundle import allocate_bay, decode, manufacture
from railvec.directory.service import freeze, load, review_catalogue, signatures
from railvec.gateway import dispatch
from railvec.queries.service import nearest, nearest_exact
from railvec.survey.contracts import Sample, Survey
from railvec.survey.service import from_file, split_export
from railvec.trace.service import Trace
from test_railbox import FIRST, SECOND, JUNE

ROOT = Path(__file__).resolve().parent.parent


def source(name):
    return ROOT / 'fixtures' / name


def signature(state):
    return {(item.sector, item.name): (item.samples.values, item.samples.n, item.samples.grid())
            for item in state.prototypes}


class TestMicrobatchInvariance(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.first = from_file(source('may-01.csv'))
        self.second = from_file(source('may-02.csv'))
        self.reference = model([FIRST, SECOND])
        self.reference_doc = manufacture(self.reference, 'may')

    def test_file_order_repetition_and_row_order_do_not_change_build(self):
        records = self.first.records + self.second.records
        variants = {
            'swapped-files': [self.first, self.second][::-1],
            'resent-file': [self.first, self.second, self.first],
            'reversed-rows': [Survey('reversed', tuple(reversed(records)))],
            'single-chunk': [Survey('whole', records)],
            'strict-duplicates': [Survey('whole', records), Survey('whole', records)],
        }
        for label, deliveries in variants.items():
            with self.subTest(layout=label):
                built = train(deliveries)
                self.assertEqual(signature(built), signature(self.reference))
                self.assertEqual(manufacture(built, 'may').fingerprint, self.reference_doc.fingerprint)
                # Re-sent identical observations must not inflate support.
                self.assertEqual(built.accepted, self.reference.accepted)

    def test_chunk_widths_rebuild_identical_centres_ranges_and_queries(self):
        packed = Survey('all', self.first.records + self.second.records)
        for width in (1, 2, 3, 4, 5, 7, 11):
            with self.subTest(width=width):
                folder = self.home / f'w{width}'
                split_export(packed, width, folder)
                chunks = [from_file(path) for path in sorted(folder.glob('*.csv'))]
                rebuilt = train(chunks)
                self.assertEqual(signature(rebuilt), signature(self.reference))
                catalogue = manufacture(rebuilt, 'may')
                self.assertEqual(catalogue.fingerprint, self.reference_doc.fingerprint)
                self.assertEqual(catalogue.document()['residual_bay'],
                                 self.reference_doc.document()['residual_bay'])
                for sector in ('main', 'yard'):
                    self.assertEqual(
                        [item.report() for item in nearest(catalogue, sector, (0, 0, 0), 2).hits],
                        [item.report() for item in nearest(self.reference_doc, sector, (0, 0, 0), 2).hits],
                    )

    def test_conflicting_observation_is_rejected_not_silently_overwritten(self):
        original = self.first.records[0]
        changed = Sample(original.sample_id, original.sector, original.prototype,
                         original.camera, (7, 0, 0))
        for deliveries in ([self.first, Survey('conflict', (changed,))],
                           [Survey('conflict', (changed,)), self.first]):
            with self.subTest(order=deliveries[0].source):
                with self.assertRaisesRegex(ValueError, 'capture differs'):
                    train(deliveries)

    def test_distinct_camera_can_reuse_sample_number(self):
        original = self.first.records[0]
        other = Sample(original.sample_id, original.sector, original.prototype,
                       'camera-9', (-3, 0, 0))
        state = train([self.first, Survey('second-camera', (other,))])
        self.assertEqual(state.accepted, len(self.first.records) + 1)
        self.assertEqual(state.repeats, 0)


class TestResidualBayAllocation(unittest.TestCase):
    def setUp(self):
        self.state = model([FIRST, SECOND])
        self.catalogue = manufacture(self.state, 'may')

    def test_auto_allocation_is_documented_and_reproducible(self):
        chosen, report = allocate_bay(self.state, 'auto')
        self.assertEqual(chosen, 'yard')
        self.assertEqual(report['ranking'][0]['sector'], 'yard')
        self.assertEqual(report['candidates'], ['yard', 'main'])
        self.assertEqual(report['deferred'], ['main'])
        # Independent of file order.
        self.assertEqual(allocate_bay(model([SECOND, FIRST]), 'auto')[0], 'yard')

    def test_bay_covers_every_prototype_of_its_sector_only(self):
        payload = self.catalogue.document()
        self.assertEqual(payload['format'], 'railgrid/2')
        bay = payload['residual_bay']
        self.assertEqual(bay['sector'], 'yard')
        self.assertEqual([entry['id'] for entry in bay['entries']], ['a-yard', 'b-yard'])
        exposed = {item['sector'] for item in payload['entries']}
        names = {item['id'] for item in payload['entries']}
        self.assertEqual(exposed, {'main', 'yard'})
        self.assertNotIn('a-main', json.dumps(bay))
        # The bay carries no coordinate that belongs to the other sector.
        for entry in bay['entries']:
            self.assertNotEqual(entry['id'], 'a-main')
        self.assertTrue(names)

    def test_explicit_pin_and_disabled_bay(self):
        pinned = manufacture(self.state, 'may', 'auto', 'main')
        self.assertEqual(pinned.bay.sector, 'main')
        self.assertIsNone(manufacture(self.state, 'may', 'none').bay)
        june = manufacture(model([JUNE]), 'june')
        self.assertIsNone(june.bay)
        self.assertEqual(june.document()['format'], 'railgrid/1')
        with self.assertRaisesRegex(ValueError, 'no fractional'):
            manufacture(model([JUNE]), 'june', 'auto', 'main')
        with self.assertRaisesRegex(ValueError, 'scheme'):
            manufacture(self.state, 'may', 'sideways')

    def test_bay_tampering_is_rejected_on_load(self):
        payload = self.catalogue.document()
        truncated = json.loads(json.dumps(payload))
        truncated['residual_bay']['entries'].pop()
        with self.assertRaisesRegex(ValueError, 'cover every prototype'):
            decode(truncated)
        relocated = json.loads(json.dumps(payload))
        relocated['residual_bay']['sector'] = 'main'
        with self.assertRaisesRegex(ValueError, 'cover every prototype'):
            decode(relocated)
        wrong_support = json.loads(json.dumps(payload))
        wrong_support['residual_bay']['entries'][0]['denominator'] = 7
        with self.assertRaisesRegex(ValueError, 'denominator'):
            decode(wrong_support)
        digest = json.loads(json.dumps(payload))
        digest['residual_bay']['entries'][0]['numerator'] = [1, 1, 0]
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            decode(digest)

    def test_roundtrip_preserves_bay_and_mode(self):
        target = Path(mkdtemp()) / 'may.json'
        expected = freeze(self.state, 'may', target)
        reopened = load(target)
        self.assertEqual(reopened.document(), expected.document())
        self.assertEqual(reopened, self.catalogue)
        self.assertEqual(reopened.mode_for('yard'), 'residual-bay')
        self.assertEqual(reopened.mode_for('main'), 'integer-grid')


class TestDevicePrecision(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.box = RailBox(self.home)
        self.path = self.home / 'may.json'
        self.state = model([FIRST, SECOND])
        self.box.train([FIRST, SECOND], 'may', self.path)
        self.box.install(self.path)

    def test_bay_sector_matches_training_exact_search(self):
        for sector in ('yard',):
            device = self.box.nearest(sector, (0, 0, 0), 2)['candidates']
            bench = nearest_exact(self.state, sector, (0, 0, 0), 2)
            self.assertEqual([(c['prototype'], c['squared_distance']) for c in device],
                             [(c['prototype'], c['squared_distance']) for c in bench])
            self.assertEqual(self.box.nearest(sector, (0, 0, 0), 2)['mode'], 'residual-bay')

    def test_other_sector_keeps_compatible_integer_search(self):
        report = self.box.nearest('main', (0, 0, 0), 2)
        self.assertEqual(report['mode'], 'integer-grid')
        self.assertEqual(report['prototype'], 'a-main')
        self.assertEqual([c['prototype'] for c in report['candidates']], ['a-main', 'b-main'])
        legacy = self.box.nearest('main', (0, 0, 0), 2, None, 'integer-grid')
        self.assertEqual(legacy['candidates'], report['candidates'])

    def test_query_cannot_borrow_or_move_the_bay(self):
        with self.assertRaisesRegex(ValueError, 'not allocated to main'):
            self.box.nearest('main', (0, 0, 0), 2, None, 'residual-bay')
        self.assertEqual(self.box.nearest('main', (0, 0, 0), 2)['mode'], 'integer-grid')
        with self.assertRaisesRegex(ValueError, 'precision'):
            self.box.nearest('yard', (0, 0, 0), 2, None, 'floating')
        # Directory inspection still shows one bay and no switch happened.
        active = self.box.active()
        self.assertEqual(active['precision'], {'main': 'integer-grid', 'yard': 'residual-bay'})

    def test_http_reports_mode_and_rejects_misplaced_precision(self):
        status, result = dispatch(self.box, '/nearest?sector=yard&v=0,0,0&limit=2')
        self.assertEqual((status, result['mode']), (200, 'residual-bay'))
        self.assertEqual(result['prototype'], 'b-yard')
        status, legacy = dispatch(self.box, '/nearest?sector=yard&v=0,0,0&limit=1&precision=integer-grid')
        self.assertEqual((status, legacy['prototype']), (200, 'a-yard'))
        status, error = dispatch(self.box, '/nearest?sector=main&v=0,0,0&precision=residual-bay')
        self.assertEqual(status, 400)
        self.assertIn('not allocated', error['error'])


class TestReviewCredential(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.box = RailBox(self.home)
        self.may = self.home / 'may.json'
        self.june = self.home / 'june.json'
        self.box.train([FIRST, SECOND], 'may', self.may)
        self.box.train([JUNE], 'june', self.june)

    def test_credential_pins_directory_sector_and_precision(self):
        self.box.install(self.may)
        first = self.box.nearest('yard', (0, 0, 0), 2, 'yard-repair')
        credential = first['review_credential']
        self.assertEqual(credential['sector'], 'yard')
        self.assertEqual(credential['mode'], 'residual-bay')
        self.assertEqual(credential['precision'], 'auto')
        self.assertEqual(credential['calibration'], 'may')
        self.assertEqual(credential['generation'], first['generation'])
        self.assertEqual(credential['fingerprint'], first['fingerprint'])
        self.assertEqual(credential['candidates'], ['b-yard', 'a-yard'])

    def test_review_survives_directory_switch_without_touching_active(self):
        first = self.box.install(self.may)
        recorded = self.box.nearest('yard', (0, 0, 0), 2, 'yard-repair')
        sequence = recorded['review_credential']['credential']
        second = self.box.install(self.june)
        self.assertNotEqual(second['generation'], first['generation'])

        reopened = RailBox(self.home)
        replay = reopened.review_credential(sequence)
        self.assertTrue(replay['winner_matches'])
        self.assertTrue(replay['matches_original'])
        self.assertEqual(replay['actual']['prototype'], 'b-yard')
        self.assertEqual(replay['fingerprint'], first['fingerprint'])
        # Replay read the pinned generation but did not activate it.
        self.assertEqual(replay['active_generation'], second['generation'])
        self.assertEqual(reopened.active()['generation'], second['generation'])

        # A genuinely new query keeps using the live directory.
        current = reopened.nearest('yard', (0, 0, 0), 2)
        self.assertEqual(current['generation'], second['generation'])
        legacy = reopened.nearest('yard', (0, 0, 0), 2, None, 'integer-grid')
        self.assertEqual(legacy['prototype'], 'a-yard')
        self.assertEqual(reopened.review('yard-repair')['generation'], second['generation'])

    def test_integer_credential_still_replays_after_swap(self):
        first = self.box.install(self.may)
        recorded = self.box.nearest('main', (0, 0, 0), 2, 'trace-line')
        sequence = recorded['review_credential']['credential']
        self.assertEqual(recorded['prototype'], 'a-main')
        self.box.install(self.june)
        replay = RailBox(self.home).review_credential(sequence)
        self.assertEqual(replay['actual']['prototype'], 'a-main')
        self.assertEqual(replay['actual']['mode'], 'integer-grid')
        self.assertEqual(replay['credential']['generation'], first['generation'])

    def test_credential_ledger_and_request_guard(self):
        self.box.install(self.may)
        self.box.nearest('main', (0, 0, 0), 1, 'alpha')
        self.box.nearest('yard', (0, 0, 0), 1, 'beta')
        ledger = self.box.credentials()
        self.assertEqual(len(ledger['credentials']), 2)
        self.assertEqual(self.box.credentials('alpha')['credentials'][0]['request'], 'alpha')
        sequence = ledger['credentials'][-1]['credential']
        with self.assertRaisesRegex(ValueError, 'different work request'):
            self.box.review_credential(sequence, 'beta')
        with self.assertRaisesRegex(ValueError, 'unknown review credential'):
            self.box.review_credential(999)

    def test_trace_rejects_other_requests_search(self):
        trace = Trace(self.home / 'trace.sqlite')
        job = trace.register('solo', 'main', (0, 0, 0), 1)
        search = nearest(load(self.may), 'yard', (0, 0, 0), 1)
        with self.assertRaisesRegex(ValueError, 'different work request'):
            trace.issue(job, 1, search, 'may')
        self.assertEqual(trace.credentials(), [])


class TestCommandVerification(unittest.TestCase):
    """Drive the real CLI in child processes, the way a field engineer would."""

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def cli(self, *arguments, status=0):
        import os
        environment = {**os.environ, 'PYTHONPATH': str(ROOT / 'src')}
        result = run([sys.executable, '-m', 'railvec', '--home', str(self.home), *map(str, arguments)],
                     capture_output=True, text=True, env=environment, cwd=ROOT)
        self.assertEqual(result.returncode, status, result.stderr)
        return json.loads(result.stdout if status == 0 else result.stderr)

    def test_microbatch_builds_agree_on_disk(self):
        packed = Survey('all', from_file(FIRST).records + from_file(SECOND).records)
        digests = set()
        for width in (1, 4, 6):
            folder = self.home / f'parts-{width}'
            split_export(packed, width, folder)
            output = self.home / f'may-{width}.json'
            self.cli('train', '--label', 'may', '--output', output, *sorted(folder.glob('*.csv')))
            digests.add(load(output).fingerprint)
        self.assertEqual(len(digests), 1)

    def test_bay_and_integer_modes_side_by_side(self):
        book = self.home / 'may.json'
        trained = self.cli('train', '--label', 'may', '--output', book, FIRST, SECOND)
        self.assertEqual(trained['allocation']['served'], 'yard')
        self.cli('install', book)
        exact_yard = self.cli('exact', 'yard', 0, 0, 0, '--limit', 2, FIRST, SECOND)
        served = self.cli('nearest', 'yard', 0, 0, 0, '--limit', 2)
        self.assertEqual([(c['prototype'], c['squared_distance']) for c in served['candidates']],
                         [(c['prototype'], c['squared_distance']) for c in exact_yard['hits']])
        self.assertEqual(served['mode'], 'residual-bay')
        legacy = self.cli('nearest', 'yard', 0, 0, 0, '--limit', 2, '--precision', 'integer-grid')
        self.assertEqual(legacy['prototype'], 'a-yard')
        self.assertEqual(self.cli('slots', book)['residual_bay']['sector'], 'yard')

    def test_credential_review_from_a_separate_process(self):
        may, june = self.home / 'may.json', self.home / 'june.json'
        self.cli('train', '--label', 'may', '--output', may, FIRST, SECOND)
        first = self.cli('install', may)
        recorded = self.cli('nearest', 'main', 0, 0, 0, '--limit', 2, '--request', 'job-cli')
        sequence = recorded['review_credential']['credential']
        self.cli('train', '--label', 'june', '--output', june, JUNE)
        second = self.cli('install', june)
        self.cli('nearest', 'main', 0, 0, 0, '--limit', 2, '--request', 'job-cli')

        replay = self.cli('review-credential', sequence)
        self.assertTrue(replay['matches_original'])
        self.assertEqual(replay['actual']['prototype'], 'a-main')
        self.assertEqual(replay['credential']['generation'], first['generation'])
        self.assertEqual(replay['active_generation'], second['generation'])
        self.assertEqual(self.cli('active')['generation'], second['generation'])
        self.assertEqual(self.cli('nearest', 'main', 0, 0, 0)['generation'], second['generation'])
        self.assertEqual(self.cli('review', 'job-cli')['generation'], second['generation'])
        self.assertEqual([row['credential'] for row in
                          self.cli('credentials', '--request', 'job-cli')['credentials']],
                         [sequence + 1, sequence])
