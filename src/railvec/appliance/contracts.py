from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Cartridge:
    generation: int
    label: str
    digest: str
    active: bool
    entries: int
    lanes: tuple[str, ...]

    def report(self):
        return {
            'generation': self.generation,
            'calibration': self.label,
            'fingerprint': self.digest,
            'active': self.active,
            'entries': self.entries,
            'lanes': list(self.lanes),
        }