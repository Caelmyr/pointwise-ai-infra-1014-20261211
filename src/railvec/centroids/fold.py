from .contracts import Model, Prototype, VectorSum


class Accumulator:
    def __init__(self):
        self.observed = {}
        self.centers = {}
        self.deliveries = 0
        self.repeats = 0

    def add(self, capture):
        self.deliveries += 1
        if capture.identity in self.observed:
            if self.observed[capture.identity] != capture:
                raise ValueError(f'capture differs for {capture.camera}/{capture.sample_id}')
            self.repeats += 1
            return False
        self.observed[capture.identity] = capture
        gain = VectorSum.of(capture.values)
        previous = self.centers.get(capture.key)
        self.centers[capture.key] = gain if previous is None else previous.combine(gain)
        return True

    def frozen(self):
        centers = tuple(
            Prototype(sector, name, total)
            for (sector, name), total in sorted(self.centers.items())
        )
        return Model(centers, self.deliveries, self.repeats)


def residual(prototype):
    total = prototype.samples
    return tuple(value - snapped * total.n for value, snapped in zip(total.values, total.grid(), strict=True))


def reconstruction(grid, numerator, denominator):
    if type(denominator) is not int or denominator < 1:
        raise ValueError('invalid sample count for vector reconstruction')
    if len(grid) != len(numerator) or len(grid) != 3:
        raise ValueError('stored residual needs three coordinates')
    totals = [base * denominator + offset for base, offset in zip(grid, numerator, strict=True)]
    return VectorSum(denominator, *totals).fractions()