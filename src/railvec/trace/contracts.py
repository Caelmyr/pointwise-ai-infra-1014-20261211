from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WorkRequest:
    request: str
    sector: str
    target: tuple[int, ...]
    limit: int

    def report(self):
        return {
            'request': self.request,
            'sector': self.sector,
            'target': list(self.target),
            'limit': self.limit,
        }


@dataclass(frozen=True, slots=True)
class Observation:
    sequence: int
    request: str
    generation: int
    winner: str
    mode: str

    def report(self):
        return {
            'observation': self.sequence,
            'request': self.request,
            'generation': self.generation,
            'prototype': self.winner,
            'mode': self.mode,
        }