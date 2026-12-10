from ..survey.contracts import Sample, Survey


def simulated(n, lanes, seed):
    from random import Random

    rng = Random(seed)
    for index in range(n):
        sector = index % lanes
        prototype = index // lanes % 11
        camera = f'cam-{index % 5}'
        center = (prototype * 4, prototype * 8 - 10, sector * 3)
        values = tuple(x + rng.randrange(-4, 5) for x in center)
        yield Sample(f'frame-{index}', f'line-{sector}', f'proto-{prototype}', camera, values)


def repackage(input_rows, seed):
    from random import Random

    rng = Random(seed)
    remixed = list(input_rows)
    for row in input_rows:
        if rng.randrange(5) == 0:
            remixed.append(row)
    rng.shuffle(remixed)
    offset = 0
    while offset < len(remixed):
        width = rng.randrange(1, min(12, len(remixed)-offset) + 1)
        yield Survey(f'delivery-{offset}', tuple(remixed[offset:offset+width]))
        offset += width


def differences(reference, actual):
    old = {(item.sector, item.name): item.samples for item in reference.prototypes}
    new = {(item.sector, item.name): item.samples for item in actual.prototypes}
    return tuple(f'{scope}/{item}' for scope, item in sorted(old.keys() | new.keys())
                 if old.get((scope, item)) != new.get((scope, item)))