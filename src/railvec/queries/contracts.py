from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class Candidate:
    prototype: str
    distance: int | Fraction
    support: int
    coords: tuple

    def report(self):
        return {
            'prototype': self.prototype,
            'squared_distance': str(self.distance),
            'support': self.support,
            'coordinates': [str(value) for value in self.coords],
        }


@dataclass(frozen=True, slots=True)
class Search:
    sector: str
    target: tuple[int, ...]
    mode: str
    fingerprint: str
    hits: tuple[Candidate, ...]

    def report(self):
        return {
            'sector': self.sector,
            'target': list(self.target),
            'mode': self.mode,
            'fingerprint': self.fingerprint,
            'candidates': [candidate.report() for candidate in self.hits],
            'prototype': self.hits[0].prototype,
        }
