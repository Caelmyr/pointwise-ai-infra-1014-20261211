from dataclasses import dataclass, field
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
class Residual:
    prototype: str
    numerator: tuple[int, ...]
    denominator: int

    def row(self):
        return {
            'id': self.prototype,
            'numerator': list(self.numerator),
            'denominator': self.denominator,
        }


@dataclass(frozen=True, slots=True)
class ResidualBay:
    """Fractional repair store for exactly one sector.

    The bay never contains a coordinate for any other sector: a device that
    was handed this catalogue cannot recover exact centres outside ``sector``.
    """

    sector: str
    entries: tuple[Residual, ...]

    def row(self):
        return {
            'sector': self.sector,
            'entries': [entry.row() for entry in self.entries],
        }

    @property
    def prototypes(self):
        return tuple(entry.prototype for entry in self.entries)


@dataclass(frozen=True, slots=True)
class Directory:
    calibration: str
    fingerprint: str
    entries: tuple[Entry, ...]
    bay: ResidualBay | None = None
    # Build-time evidence for the allocation; transport keeps it out of the
    # fingerprint and out of equality, since it is a training report, not a
    # property of the installed bytes.
    strategy: dict | None = field(default=None, compare=False, repr=False)

    def document(self):
        payload = {
            'format': 'railgrid/2' if self.bay is not None else 'railgrid/1',
            'calibration': self.calibration,
            'fingerprint': self.fingerprint,
            'entries': [entry.row() for entry in self.entries],
        }
        if self.bay is not None:
            payload['residual_bay'] = self.bay.row()
        return payload

    def sector(self, scope: str) -> Iterable[Entry]:
        return (entry for entry in self.entries if entry.sector == scope)

    def mode_for(self, scope: str) -> str:
        if self.bay is not None and self.bay.sector == scope:
            return 'residual-bay'
        return 'integer-grid'

    def precision(self):
        return {sector: self.mode_for(sector) for sector in sorted({entry.sector for entry in self.entries})}
