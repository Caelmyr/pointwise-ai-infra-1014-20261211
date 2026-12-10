from dataclasses import dataclass

AXES = ('width', 'texture', 'pitch')


@dataclass(frozen=True, slots=True)
class Sample:
    sample_id: str
    sector: str
    prototype: str
    camera: str
    values: tuple[int, ...]

    @property
    def key(self):
        return self.sector, self.prototype

    @property
    def identity(self):
        return self.camera, self.sample_id

    def export(self):
        return {
            'sample': self.sample_id,
            'sector': self.sector,
            'prototype': self.prototype,
            'camera': self.camera,
            **dict(zip(AXES, self.values, strict=True)),
        }


@dataclass(frozen=True, slots=True)
class Survey:
    source: str
    records: tuple[Sample, ...]

    @property
    def cameras(self):
        return sorted({record.camera for record in self.records})

    @property
    def scopes(self):
        return sorted({record.sector for record in self.records})

    def describe(self):
        return {
            'source': self.source,
            'records': len(self.records),
            'cameras': self.cameras,
            'sectors': self.scopes,
        }