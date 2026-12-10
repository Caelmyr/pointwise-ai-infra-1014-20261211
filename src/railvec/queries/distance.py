from heapq import nsmallest
from .contracts import Candidate, Search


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