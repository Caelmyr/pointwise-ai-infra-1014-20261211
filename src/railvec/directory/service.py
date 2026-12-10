import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .bundle import decode, manufacture


def load(path):
    with Path(path).open(encoding='utf-8') as source:
        return decode(json.load(source))


def freeze(model, calibration, target):
    catalogue = manufacture(model, calibration)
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
    return {
        'previous': first.fingerprint,
        'current': second.fingerprint,
        'added': [list(key) for key in sorted(after.keys() - before.keys())],
        'removed': [list(key) for key in sorted(before.keys() - after.keys())],
        'moved': [list(key) for key in sorted(before.keys() & after.keys()) if before[key].center != after[key].center],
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
    return {
        **result,
        'calibration': catalogue.calibration,
        'entry_count': len(catalogue.entries),
        'sectors': sectors,
    }


def distinct_generations(paths):
    contents = [load(path) for path in paths]
    return {catalogue.fingerprint: catalogue.calibration for catalogue in contents}
