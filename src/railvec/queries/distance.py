from heapq import nsmallest

from .contracts import Candidate, Search
from ..centroids.fold import reconstruction

MODES = ('auto', 'integer-grid', 'residual-bay')


def squared(left, right):
    if len(left) != len(right):
        raise ValueError('coordinate dimensions differ')
    return sum((x-y)**2 for x, y in zip(left, right, strict=True))


def best(pool, target, limit):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('candidate limit must be between 1 and 100')
    return tuple(nsmallest(
        limit,
        (Candidate(name, squared(values, target), support, values) for name, values, support in pool),
        key=lambda candidate: (candidate.distance, candidate.prototype),
    ))


def grid_search(directory, sector, target, limit):
    pool = ((item.prototype, item.center, item.samples) for item in directory.sector(sector))
    closest = best(pool, target, limit)
    if not closest:
        raise ValueError(f'no catalogue entries for {sector}')
    return Search(sector, target, 'integer-grid', directory.fingerprint, closest)


def bay_search(directory, sector, target, limit):
    """Exact search from the residual bay that covers ``sector``.

    Coordinates are reconstructed as ``(center * support + numerator) / support``
    so distances compare the original rational centre. Ties are still settled by
    prototype name through :func:`best`.
    """
    if directory.bay is None or directory.bay.sector != sector:
        raise ValueError(f'residual bay is not allocated to {sector}')
    offsets = {item.prototype: item for item in directory.bay.entries}
    pool = []
    for item in directory.sector(sector):
        stored = offsets.get(item.prototype)
        if stored is None:
            raise ValueError(f'residual bay does not cover {sector}/{item.prototype}')
        values = reconstruction(item.center, stored.numerator, stored.denominator)
        pool.append((item.prototype, values, item.samples))
    closest = best(pool, target, limit)
    if not closest:
        raise ValueError(f'no catalogue entries for {sector}')
    return Search(sector, target, 'residual-bay', directory.fingerprint, closest)


def resolve_mode(directory, sector, precision):
    if precision not in MODES:
        raise ValueError('precision must be auto, integer-grid or residual-bay')
    available = directory.mode_for(sector)
    if precision == 'auto':
        return available
    if precision == 'residual-bay' and available != 'residual-bay':
        raise ValueError(f'residual bay is not allocated to {sector}')
    return precision


def search(directory, sector, target, limit, precision='auto'):
    mode = resolve_mode(directory, sector, precision)
    if mode == 'residual-bay':
        return bay_search(directory, sector, target, limit)
    return grid_search(directory, sector, target, limit)


def compare_matches(before, after):
    if before.target != after.target or before.sector != after.sector:
        raise ValueError('queries must have the same target and sector')
    previous = {item.prototype: item for item in before.hits}
    current = {item.prototype: item for item in after.hits}
    return {
        'kept_winner': before.hits[0].prototype == after.hits[0].prototype,
        'rank_before': [item.prototype for item in before.hits],
        'rank_after': [item.prototype for item in after.hits],
        'only_before': sorted(previous.keys() - current.keys()),
        'only_after': sorted(current.keys() - previous.keys()),
        'changed_distance': sorted(key for key in previous.keys() & current.keys()
                                   if previous[key].distance != current[key].distance),
    }
