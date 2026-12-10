from .distance import MODES, best, compare_matches, grid_search, resolve_mode, search
from ..survey.service import query_vector, symbol


def nearest(directory, sector, target, limit=3, precision='auto'):
    scope = symbol(sector, 'sector')
    values = query_vector(target)
    return search(directory, scope, values, limit, precision)


def nearest_exact(model, sector, target, limit=3):
    scope = symbol(sector, 'sector')
    coords = query_vector(target)
    pool = (
        (prototype.name, prototype.samples.fractions(), prototype.samples.n)
        for prototype in model.prototypes if prototype.sector == scope
    )
    return [candidate.report() for candidate in best(pool, coords, limit)]


def changes(first, second, sector, target, limit=3, precision='auto'):
    before = nearest(first, sector, target, limit, precision)
    after = nearest(second, sector, target, limit, precision)
    return {'sector': before.sector, 'target': list(before.target), **compare_matches(before, after)}


def sector_inventory(directory):
    counts = {}
    for item in directory.entries:
        entry = counts.setdefault(item.sector, {'prototypes': 0, 'max_support': 0})
        entry['prototypes'] += 1
        entry['max_support'] = max(entry['max_support'], item.samples)
    return counts


def batch_search(directory, requests, limit, precision='auto'):
    rows = []
    for sequence, request in enumerate(requests):
        if not isinstance(request, dict) or set(request) != {'sector', 'target'}:
            raise ValueError(f'invalid batch row {sequence}')
        rows.append(nearest(directory, request['sector'], request['target'], limit, precision).report())
    return {'fingerprint': directory.fingerprint, 'matched': len(rows), 'queries': rows}


def check_grid_recall(model, directory, challenges, limit, precision='integer-grid'):
    """Audit how often the stored representation agrees with the exact centres.

    Defaults to the integer grid on purpose: that is the representation under
    audit, even when the directory now also carries a residual bay for one
    sector.
    """
    disagreements = []
    for number, request in enumerate(challenges):
        scope = request['sector']
        target = request['target']
        expected = nearest_exact(model, scope, target, limit)
        if not expected:
            raise ValueError(f'training set does not cover {scope}')
        actual = nearest(directory, scope, target, limit, precision).report()
        chosen = expected[0]['prototype']
        if actual['prototype'] != chosen:
            disagreements.append({
                'row': number,
                'sector': scope,
                'target': list(target),
                'expected': chosen,
                'served': actual['prototype'],
                'mode': actual['mode'],
                'within_returned': any(item['prototype'] == chosen for item in actual['candidates']),
            })
    return {'fingerprint': directory.fingerprint, 'mismatches': disagreements}


def candidate_margin(search):
    if len(search.hits) < 2:
        return None
    first, second = search.hits[:2]
    delta = second.distance - first.distance
    return {
        'chosen': first.prototype,
        'runner_up': second.prototype,
        'squared_margin': str(delta),
        'name_breaks_tie': delta == 0,
        'mode': search.mode,
    }


def replay_generation(directory, request, precision='auto'):
    result = nearest(directory, request.sector, request.target, request.limit, precision)
    return {
        'sector': result.sector,
        'fingerprint': result.fingerprint,
        'mode': result.mode,
        'request': request.request,
        'winner': result.hits[0].prototype,
        'margin': candidate_margin(result),
        'candidate_count': len(result.hits),
    }


def requested_sector_has_entries(directory, name):
    return any(directory.sector(symbol(name, 'sector')))
