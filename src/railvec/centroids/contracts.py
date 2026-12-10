from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class VectorSum:
    n: int
    width: int
    texture: int
    pitch: int

    @classmethod
    def of(cls, values):
        return cls(1, *values)

    @property
    def values(self):
        return self.width, self.texture, self.pitch

    def combine(self, other):
        return VectorSum(
            self.n + other.n,
            self.width + other.width,
            self.texture + other.texture,
            self.pitch + other.pitch,
        )

    def fractions(self):
        if self.n <= 0:
            raise ValueError('empty prototype')
        return tuple(Fraction(value, self.n) for value in self.values)

    def grid(self):
        return tuple(round(value) for value in self.fractions())


@dataclass(frozen=True, slots=True)
class Prototype:
    sector: str
    name: str
    samples: VectorSum

    def row(self):
        return {
            'sector': self.sector,
            'prototype': self.name,
            'records': self.samples.n,
            'sum': list(self.samples.values),
            'grid': list(self.samples.grid()),
        }


@dataclass(frozen=True, slots=True)
class Model:
    prototypes: tuple[Prototype, ...]
    deliveries: int
    repeats: int

    @property
    def accepted(self):
        return self.deliveries - self.repeats

    def report(self):
        return {
            'delivered': self.deliveries,
            'accepted': self.accepted,
            'repeated': self.repeats,
            'centroids': [prototype.row() for prototype in self.prototypes],
        }