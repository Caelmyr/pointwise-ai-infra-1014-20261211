from .fold import Accumulator, reconstruction, residual


def train(surveys):
    combined = Accumulator()
    for survey in surveys:
        for record in survey.records:
            combined.add(record)
    state = combined.frozen()
    if not state.accepted:
        raise ValueError('calibration needs at least one capture')
    return state


def quality_report(model):
    from collections import defaultdict

    sectors = defaultdict(list)
    for prototype in model.prototypes:
        sectors[prototype.sector].append(prototype)
    report = []
    for sector, centers in sorted(sectors.items()):
        grids = {center.samples.grid() for center in centers}
        remaining = [center for center in centers if any(residual(center))]
        report.append({
            'sector': sector,
            'centroids': len(centers),
            'shared_grid_slots': len(centers) - len(grids),
            'needs_fractional_storage': len(remaining),
            'largest_training_support': max(center.samples.n for center in centers),
        })
    return report


def restore(grid, delta, support):
    return reconstruction(grid, delta, support)


def inspect_center(model, sector, name):
    for candidate in model.prototypes:
        if (candidate.sector, candidate.name) == (sector, name):
            vector = candidate.samples
            return {
                **candidate.row(),
                'exact': [str(value) for value in vector.fractions()],
                'residual_numerator': list(residual(candidate)),
                'residual_denominator': vector.n,
            }
    raise ValueError('unknown training prototype')


def check_models(previous, current):
    first = {(item.sector, item.name): item.samples for item in previous.prototypes}
    second = {(item.sector, item.name): item.samples for item in current.prototypes}
    changes = []
    for sector, name in sorted(first.keys() | second.keys()):
        left = first.get((sector, name))
        right = second.get((sector, name))
        if left != right:
            changes.append({
                'sector': sector,
                'prototype': name,
                'previous_support': left.n if left is not None else 0,
                'current_support': right.n if right is not None else 0,
                'grid_retained': left is not None and right is not None and left.grid() == right.grid(),
            })
    return {'same_training': not changes, 'changes': changes}
