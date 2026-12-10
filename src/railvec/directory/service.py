import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .bundle import decode, manufacture


def load(path):
    with Path(path).open(encoding='utf-8') as source:
        return decode(json.load(source))


def freeze(model, calibration, target, scheme='auto', pin=None):
    catalogue = manufacture(model, calibration, scheme, pin)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    scratch = None
    try:
        with NamedTemporaryFile('w', dir=target.parent, encoding='utf-8', delete=False) as output:
            scratch = Path(output.name)
            json.dump(catalogue.document(), output, indent=2)
            output.write('\n')
            output.flush()
            os.fsync(output.fileno())
        scratch.replace(target)
    finally:
        if scratch:
            scratch.unlink(missing_ok=True)
    return catalogue


def signatures(first, second):
    before = {(row.sector, row.prototype): row for row in first.entries}
    after = {(row.sector, row.prototype): row for row in second.entries}
    left_sector = None if first.bay is None else first.bay.sector
    right_sector = None if second.bay is None else second.bay.sector
    left = {} if first.bay is None else {item.prototype: item for item in first.bay.entries}
    right = {} if second.bay is None else {item.prototype: item for item in second.bay.entries}
    return {
        'previous': first.fingerprint,
        'current': second.fingerprint,
        'added': [list(key) for key in sorted(after.keys() - before.keys())],
        'removed': [list(key) for key in sorted(before.keys() - after.keys())],
        'moved': [list(key) for key in sorted(before.keys() & after.keys()) if before[key].center != after[key].center],
        'bay_before': left_sector,
        'bay_after': right_sector,
        'bay_changed': [
            {'sector': left_sector, 'prototype': name} for name in sorted(left.keys() - right.keys())
        ] + [
            {'sector': right_sector, 'prototype': name} for name in sorted(right.keys() - left.keys())
        ] + [
            {'sector': right_sector, 'prototype': name} for name in sorted(left.keys() & right.keys())
            if left[name] != right[name] or left_sector != right_sector
        ],
    }


def unpack(document):
    return decode(document)


def grid_aliases(catalogue):
    groups = {}
    for entry in catalogue.entries:
        key = entry.sector, entry.center
        groups.setdefault(key, []).append(entry)
    aliases = []
    for (sector, coordinates), entries in sorted(groups.items()):
        if len(entries) > 1:
            aliases.append({
                'sector': sector,
                'coordinates': list(coordinates),
                'prototypes': [entry.prototype for entry in entries],
                'total_training_support': sum(entry.samples for entry in entries),
            })
    return {'fingerprint': catalogue.fingerprint, 'aliases': aliases}


def review_catalogue(catalogue):
    result = grid_aliases(catalogue)
    sectors = {}
    for entry in catalogue.entries:
        details = sectors.setdefault(entry.sector, {'count': 0, 'training_total': 0, 'minimum_training': entry.samples})
        details['count'] += 1
        details['training_total'] += entry.samples
        details['minimum_training'] = min(details['minimum_training'], entry.samples)
    for sector, details in sectors.items():
        details['precision'] = catalogue.mode_for(sector)
    return {
        **result,
        'calibration': catalogue.calibration,
        'entry_count': len(catalogue.entries),
        'sectors': sectors,
        'residual_bay': None if catalogue.bay is None else {
            'sector': catalogue.bay.sector,
            'prototypes': list(catalogue.bay.prototypes),
            'denominators': {item.prototype: item.denominator for item in catalogue.bay.entries},
        },
        'precision': catalogue.precision(),
    }


def distinct_generations(paths):
    contents = [load(path) for path in paths]
    return {catalogue.fingerprint: catalogue.calibration for catalogue in contents}
