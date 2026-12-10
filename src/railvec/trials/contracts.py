from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Probe:
    records: int
    repeats: int
    elapsed: tuple[float, ...]
    peak: int
    centroids: int

    def report(self):
        ordered = sorted(self.elapsed)
        p95 = ordered[(95 * self.repeats + 99) // 100 - 1]
        return {
            'records': self.records,
            'repeats': self.repeats,
            'centroids': self.centroids,
            'p95_ms': p95 * 1000,
            'peak_bytes': self.peak,
            'throughput_per_s': self.records * self.repeats / sum(ordered),
        }


@dataclass(frozen=True, slots=True)
class Repartition:
    chunks: int
    delivered: int
    accepted: int
    changed: tuple[str, ...]

    def report(self):
        return {
            'chunks': self.chunks,
            'delivered': self.delivered,
            'accepted': self.accepted,
            'changed': list(self.changed),
        }