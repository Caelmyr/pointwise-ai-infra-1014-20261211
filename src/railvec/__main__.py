import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .appliance.service import Appliance
from .centroids.service import inspect_center, quality_report, train
from .directory.bundle import SCHEMES
from .directory.service import freeze, load, review_catalogue, signatures
from .queries.distance import MODES
from .queries.service import batch_search, changes, nearest, nearest_exact, sector_inventory
from .survey.service import from_file, profile, split_export
from .trace.service import Trace
from .trials.service import bench, fuzz, scaled_bench, width_grid


def model(files):
    return train(map(from_file, files))


class RailBox:
    def __init__(self, home):
        self.device = Appliance(Path(home) / 'cartridges.sqlite')
        self.trace = Trace(Path(home) / 'trace.sqlite')

    def train(self, files, label, output, bay='auto', sector=None):
        observed = model(files)
        catalogue = freeze(observed, label, output, bay, sector)
        return {
            'catalogue': catalogue.document(),
            'training': observed.report(),
            'quality': quality_report(observed),
            'allocation': catalogue.strategy,
        }

    def examine(self, files):
        return profile(map(from_file, files))

    def exact(self, files, sector, target, limit):
        return {'hits': nearest_exact(model(files), sector, target, limit)}

    def install(self, catalogue):
        return self.device.install(load(catalogue)).report()

    def active(self):
        mark, content = self.device.snapshot()
        return {**mark.report(), 'inventory': sector_inventory(content)}

    def rollback(self, generation):
        return self.device.rollback(generation).report()

    def nearest(self, sector, target, limit, request=None, precision='auto'):
        cartridge, content = self.device.snapshot()
        match = nearest(content, sector, target, limit, precision)
        result = {
            **match.report(),
            'generation': cartridge.generation,
            'calibration': cartridge.label,
            'precision': precision,
        }
        if request is not None:
            job = self.trace.register(request, sector, target, limit)
            observation, credential = self.trace.issue(
                job, cartridge.generation, match, cartridge.label, precision)
            result['observed'] = observation.report()
            result['review_credential'] = credential.report()
        return result

    def review(self, request):
        job = self.trace.request(request)
        return self.nearest(job.sector, job.target, job.limit)

    def review_credential(self, sequence, request=None):
        """Replay a saved query against the directory it was recorded on.

        Reading the pinned generation never touches ``active_slot``; a request
        made afterwards still uses the live directory.
        """
        credential = self.trace.credential(sequence)
        cartridge, content = self.device.snapshot(credential.generation)
        if content.fingerprint != credential.fingerprint:
            raise ValueError('review credential no longer matches its cartridge')
        if cartridge.label != credential.calibration:
            raise ValueError('review credential calibration is unavailable')
        if request is not None and request != credential.request:
            raise ValueError('credential belongs to a different work request')
        match = nearest(content, credential.sector, credential.target,
                        credential.limit, credential.precision)
        observed = match.report()
        expected = list(credential.candidates)
        served = [candidate.prototype for candidate in match.hits]
        return {
            'credential': credential.report(),
            'fingerprint': content.fingerprint,
            'mode': match.mode,
            'actual': observed,
            'matches_original': served == expected,
            'winner_matches': observed['prototype'] == credential.winner,
            'active_generation': self.device.snapshot()[0].generation,
        }

    def credentials(self, request=None):
        return {'credentials': self.trace.credentials(request)}

    def credential(self, credential, request=None):
        found = self.trace.credential(credential)
        if request is not None and request != found.request:
            raise ValueError('credential belongs to a different work request')
        return found.report()

    def history(self, request):
        return {'observations': self.trace.history(request)}

    def compare(self, first, second, sector, target, limit, precision='auto'):
        a, b = load(first), load(second)
        return {'directory': signatures(a, b), 'search': changes(a, b, sector, target, limit, precision)}

    def swaps(self):
        return {'swaps': self.device.swaps()}


    def split(self, source, width, folder):
        return split_export(from_file(source), width, folder)

    def center(self, sector, prototype, files):
        return inspect_center(model(files), sector, prototype)

    def slots(self, catalogue):
        return review_catalogue(load(catalogue))

    def cartridges(self, first, limit):
        return {
            'page': [item.report() for item in self.device.installed_generations(first, limit)],
            'engagements': self.device.use_counts(),
        }

    def batch(self, source, limit, precision='auto'):
        with Path(source).open(encoding='utf-8') as material:
            requests = json.load(material)
        if not isinstance(requests, list):
            raise ValueError('batch needs an array')
        mark, content = self.device.snapshot()
        return {**batch_search(content, requests, limit, precision),
                'generation': mark.generation, 'calibration': mark.label}

    def observation(self, sequence):
        return self.trace.observation(sequence)

    def request_changes(self, request):
        return self.trace.changed(request)


def demo():
    with TemporaryDirectory() as folder:
        box = RailBox(folder)
        book = Path(folder) / 'may.json'
        files = list(map(str, sorted(Path('fixtures').glob('may-*.csv'))))
        trained = box.train(files, 'may', book)
        installed = box.install(book)
        found = box.nearest('main', (0, 0, 0), 2, 'ticket-5')
        return {'training': trained['quality'], 'install': installed, 'query': found}


def add_query(command, precision=False):
    command.add_argument('sector')
    command.add_argument('target', nargs=3)
    command.add_argument('--limit', type=int, default=2)
    if precision:
        command.add_argument('--precision', choices=MODES, default='auto')


def cli():
    parser = argparse.ArgumentParser(description='Train and query a track inspection vector box')
    parser.add_argument('--home', default='state')
    commands = parser.add_subparsers(dest='action', required=True)
    for name in ('demo', 'active', 'swaps'):
        commands.add_parser(name)
    split = commands.add_parser('split')
    split.add_argument('source')
    split.add_argument('width', type=int)
    split.add_argument('folder')
    center = commands.add_parser('center')
    center.add_argument('sector')
    center.add_argument('prototype')
    center.add_argument('files', nargs='+')
    commands.add_parser('slots').add_argument('catalogue')
    mounted = commands.add_parser('cartridges')
    mounted.add_argument('--first', type=int, default=1)
    mounted.add_argument('--limit', type=int, default=40)
    batch = commands.add_parser('batch')
    batch.add_argument('source')
    batch.add_argument('--limit', type=int, default=2)
    batch.add_argument('--precision', choices=MODES, default='auto')
    commands.add_parser('observation').add_argument('sequence', type=int)
    commands.add_parser('request-changes').add_argument('request')
    scale = commands.add_parser('scale')
    scale.add_argument('--start', type=int, default=150)
    scale.add_argument('--points', type=int, default=3)
    scale.add_argument('--repeats', type=int, default=3)
    widths = commands.add_parser('widths')
    widths.add_argument('widths', type=int, nargs='+')
    widths.add_argument('--records', type=int, default=149)
    widths.add_argument('--seed', type=int, default=5)
    fit = commands.add_parser('train')
    fit.add_argument('--label', required=True)
    fit.add_argument('--output', required=True)
    fit.add_argument('--bay', choices=SCHEMES, default='auto')
    fit.add_argument('--sector', default=None,
                     help='pin the residual bay to a sector that needs fractional storage')
    fit.add_argument('files', nargs='+')
    commands.add_parser('examine').add_argument('files', nargs='+')
    exact = commands.add_parser('exact')
    add_query(exact)
    exact.add_argument('files', nargs='+')
    commands.add_parser('install').add_argument('catalogue')
    commands.add_parser('rollback').add_argument('generation', type=int)
    query = commands.add_parser('nearest')
    add_query(query, precision=True)
    query.add_argument('--request')
    commands.add_parser('review').add_argument('request')
    review_credential = commands.add_parser('review-credential')
    review_credential.add_argument('sequence', type=int, metavar='credential')
    review_credential.add_argument('--request', default=None)
    commands.add_parser('history').add_argument('request')
    credential = commands.add_parser('credential')
    credential.add_argument('credential', type=int)
    credential.add_argument('--request', default=None)
    commands.add_parser('credentials').add_argument('--request', default=None)
    compare = commands.add_parser('compare')
    compare.add_argument('first')
    compare.add_argument('second')
    add_query(compare, precision=True)
    bench_cmd = commands.add_parser('bench')
    bench_cmd.add_argument('--records', type=int, default=1200)
    bench_cmd.add_argument('--repeats', type=int, default=5)
    fuzz_cmd = commands.add_parser('fuzz')
    fuzz_cmd.add_argument('--records', type=int, default=200)
    fuzz_cmd.add_argument('--attempts', type=int, default=15)
    fuzz_cmd.add_argument('--seed', type=int, default=17)
    server = commands.add_parser('serve')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', type=int, default=8080)
    return parser


def main(argv=None):
    from .gateway import serve

    args = vars(cli().parse_args(argv))
    action, home = args.pop('action'), args.pop('home')
    box = RailBox(home)
    try:
        if action == 'serve':
            serve(box, **args)
            return 0
        operation = {'demo': demo, 'bench': bench, 'fuzz': fuzz, 'scale': scaled_bench, 'widths': width_grid}.get(action)
        result = (operation or getattr(box, action.replace('-', '_')))(**args)
    except (OSError, ValueError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
