from dataclasses import dataclass
from collections.abc import Iterable


@dataclass(frozen=True, slots=True)
class Entry:
    sector: str
    prototype: str
    center: tuple[int, ...]
    samples: int

    def row(self):
        return {
            'sector': self.sector,
            'id': self.prototype,
            'center': list(self.center),
            'support': self.samples,
        }


@dataclass(frozen=True, slots=True)
class Directory:
    calibration: str
    fingerprint: str
    entries: tuple[Entry, ...]

    def document(self):
        return {
            'format': 'railgrid/1',
            'calibration': self.calibration,
            'fingerprint': self.fingerprint,
            'entries': [entry.row() for entry in self.entries],
        }

    def sector(self, scope: str) -> Iterable[Entry]:
        return (entry for entry in self.entries if entry.sector == scope)