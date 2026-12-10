from collections import Counter
import csv
from pathlib import Path

from .contracts import AXES
from .csvwire import FIELDS, coordinate, symbol, unpack


def from_file(path):
    path = Path(path)
    with path.open(newline='', encoding='utf-8') as source:
        return unpack(source, path.name)


def to_file(path, records):
    with Path(path).open('w', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        for row in records:
            writer.writerow(row.export())


def query_vector(texts):
    if len(texts) != len(AXES):
        raise ValueError('query requires width, texture and pitch')
    return tuple(coordinate(text, axis) for text, axis in zip(texts, AXES, strict=True))


def profile(surveys):
    by_camera = Counter()
    by_prototype = Counter()
    sources = []
    for survey in surveys:
        sources.append(survey.describe())
        for sample in survey.records:
            by_camera[sample.camera] += 1
            by_prototype[sample.sector, sample.prototype] += 1
    return {
        'files': sources,
        'cameras': dict(sorted(by_camera.items())),
        'prototypes': [
            {'sector': sector, 'prototype': prototype, 'capture_count': count}
            for (sector, prototype), count in sorted(by_prototype.items())
        ],
    }


def split_export(survey, width, folder):
    if type(width) is not int or not 1 <= width <= 50_000:
        raise ValueError('invalid export chunk width')
    output = Path(folder)
    output.mkdir(parents=True, exist_ok=True)
    deliveries = []
    for begin in range(0, len(survey.records), width):
        chunk = survey.records[begin:begin+width]
        name = output / f'capture-{begin:06d}.csv'
        if name.exists():
            raise ValueError(f'chunk already exists: {name.name}')
        to_file(name, chunk)
        deliveries.append({
            'file': name.name,
            'first_offset': begin,
            'capture_count': len(chunk),
            'sectors': sorted({item.sector for item in chunk}),
        })
    return {'source': survey.source, 'deliveries': deliveries}


def camera_support(surveys, sector):
    symbol(sector, 'sector')
    support = {}
    for delivery in surveys:
        for capture in delivery.records:
            if capture.sector == sector:
                support.setdefault(capture.camera, set()).add(capture.sample_id)
    return {key: len(value) for key, value in sorted(support.items())}
