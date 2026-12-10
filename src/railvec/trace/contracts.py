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
    precision: str = 'auto'
    fingerprint: str = ''

    def report(self):
        return {
            'observation': self.sequence,
            'request': self.request,
            'generation': self.generation,
            'prototype': self.winner,
            'mode': self.mode,
            'precision': self.precision,
            'fingerprint': self.fingerprint,
        }


@dataclass(frozen=True, slots=True)
class Credential:
    sequence: int
    request: str
    sector: str
    target: tuple[int, ...]
    limit: int
    generation: int
    fingerprint: str
    mode: str
    precision: str
    calibration: str
    winner: str
    candidates: tuple[str, ...]

    def report(self):
        return {
            'credential': self.sequence,
            'request': self.request,
            'sector': self.sector,
            'target': list(self.target),
            'limit': self.limit,
            'generation': self.generation,
            'fingerprint': self.fingerprint,
            'mode': self.mode,
            'precision': self.precision,
            'calibration': self.calibration,
            'prototype': self.winner,
            'candidates': list(self.candidates),
        }
