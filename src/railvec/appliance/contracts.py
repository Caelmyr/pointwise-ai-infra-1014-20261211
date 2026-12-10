from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Cartridge:
    generation: int
    label: str
    digest: str
    active: bool
    entries: int
    lanes: tuple[str, ...]
    precision: dict = field(default_factory=dict)
    bay: str | None = None

    def report(self):
        return {
            'generation': self.generation,
            'calibration': self.label,
            'fingerprint': self.digest,
            'active': self.active,
            'entries': self.entries,
            'lanes': list(self.lanes),
            'precision': dict(self.precision),
            'residual_bay': self.bay,
        }
