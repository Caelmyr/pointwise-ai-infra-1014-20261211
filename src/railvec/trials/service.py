from time import perf_counter
import tracemalloc

from .contracts import Probe, Repartition
from .perturb import differences, repackage, simulated
from ..survey.contracts import Survey
from ..centroids.service import train


def bench(records, repeats, seed=5):
    if not 1 <= records <= 100000 or not 1 <= repeats <= 25:
        raise ValueError('benchmark dimensions out of range')
    source = Survey('simulation', tuple(simulated(records, 3, seed)))
    elapsed = []
    tracemalloc.start()
    try:
        for _ in range(repeats):
            start = perf_counter()
            result = train([source])
            elapsed.append(perf_counter() - start)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return Probe(records, repeats, tuple(elapsed), peak, len(result.prototypes)).report()


def fuzz(records, attempts, seed):
    if not 1 <= records <= 5000 or not 1 <= attempts <= 300:
        raise ValueError('replay dimensions out of range')
    rows = tuple(simulated(records, 2, seed))
    expected = train([Survey('reference', rows)])
    outcomes = []
    for iteration in range(attempts):
        deliveries = list(repackage(rows, seed + iteration))
        model = train(deliveries)
        outcomes.append(Repartition(len(deliveries), model.deliveries, model.accepted, differences(expected, model)))
    errors = [outcome.report() for outcome in outcomes if outcome.changed]
    return {
        'attempts': attempts,
        'seed': seed,
        'divergent': len(errors),
        'failures': errors[:8],
        'max_chunks': max(outcome.chunks for outcome in outcomes),
    }


def scaled_bench(start, points, repeats):
    if not 1 <= points <= 6 or not 1 <= start <= 100000 // (2**(points-1)):
        raise ValueError('invalid scale dimensions')
    measurements = []
    for power in range(points):
        size = start * 2**power
        row = bench(size, repeats)
        row['peak_memory_per_record'] = row['peak_bytes'] / size
        measurements.append(row)
    return {'runs': measurements, 'largest': measurements[-1]['records']}


def width_grid(records, widths, seed):
    if not 1 <= records <= 5000 or not widths:
        raise ValueError('missing work for width grid')
    rows = tuple(simulated(records, 3, seed))
    reference = train([Survey('whole', rows)])
    outcomes = []
    for width in widths:
        if type(width) is not int or not 1 <= width <= 5000:
            raise ValueError('invalid width')
        batches = [Survey(f'part-{index}', rows[index:index+width]) for index in range(0, records, width)]
        report = train(batches)
        outcomes.append({
            'width': width,
            'batches': len(batches),
            'last_batch': len(batches[-1].records),
            'accepted': report.accepted,
            'different': differences(reference, report),
        })
    return {'results': outcomes}


def camera_loss(records, seed):
    if not 5 <= records <= 5000:
        raise ValueError('camera loss needs at least five samples')
    frames = tuple(simulated(records, 3, seed))
    baseline = train([Survey('all-cameras', frames)])
    return {
        camera: differences(baseline, train([Survey('loss', tuple(row for row in frames if row.camera != camera))]))
        for camera in sorted({row.camera for row in frames})
    }


def capture_loss_summary(records, seed):
    audit = camera_loss(records, seed)
    return {'seed': seed, 'records': records, 'affected': {key: len(value) for key, value in audit.items()}}
