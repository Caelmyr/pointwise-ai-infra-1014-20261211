from hashlib import sha256
import json

from .contracts import Directory, Entry, Residual, ResidualBay
from ..centroids.fold import residual as residual_of
from ..survey.service import query_vector, symbol

SCHEMES = ('auto', 'none')


def _entry_rows(rows):
    return [row.row() for row in rows]


def identity(calibration, rows, bay=None):
    envelope = {'calibration': calibration, 'entries': _entry_rows(rows)}
    if bay is not None:
        envelope['residual_bay'] = bay.row()
    canonical = json.dumps(envelope, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return sha256(canonical.encode()).hexdigest()


def _sector_stats(model):
    """Per-sector evidence used to allocate the single residual bay.

    Ranking is total and data-only: prototypes that collide on the integer grid
    first, then prototypes whose true centre is fractional, then training
    support, then the sector name (descending). The sector name is the final
    discriminator so two different allocations can never tie.
    """
    stats = {}
    for prototype in model.prototypes:
        details = stats.setdefault(prototype.sector, {'slots': set(), 'centers': [], 'support': 0})
        details['slots'].add(prototype.samples.grid())
        details['centers'].append(prototype)
        details['support'] += prototype.samples.n
    ranked = []
    for sector, details in stats.items():
        collisions = len(details['centers']) - len(details['slots'])
        fractional = sum(1 for center in details['centers'] if any(residual_of(center)))
        ranked.append(((collisions, fractional, details['support'], sector), sector))
    ranked.sort(reverse=True)
    return [{'sector': sector, 'collisions': key[0], 'fractional': key[1], 'support': key[2]}
            for key, sector in ranked]


def allocate_bay(model, scheme, pin=None):
    """Choose which sector, if any, receives the single residual bay.

    ``scheme`` is ``auto`` (rank candidates) or ``none`` (no bay). ``pin`` names
    a sector that a caller has already decided to equip; it must be a candidate
    that actually needs fractional storage, otherwise the request would hide a
    failure. Returns ``(sector or None, strategy report)``.
    """
    if scheme not in SCHEMES:
        raise ValueError('residual bay scheme must be auto or none')
    ranking = _sector_stats(model)
    candidates = [item['sector'] for item in ranking if item['fractional'] or item['collisions']]
    if pin is not None:
        pin = symbol(pin, 'residual bay sector')
        if scheme != 'auto':
            raise ValueError('an explicit residual bay cannot be combined with none')
        if pin not in candidates:
            raise ValueError(f'residual bay sector {pin} has no fractional or colliding centre')
        chosen = pin
    elif scheme == 'none' or not candidates:
        chosen = None
    else:
        chosen = candidates[0]
    reason = 'no sector needs fractional storage' if chosen is None else \
        'collisions, fractional prototypes, training support, sector name desc'
    report = {
        'scheme': scheme,
        'ranking': ranking,
        'candidates': candidates,
        'served': chosen,
        'deferred': [item['sector'] for item in ranking if item['sector'] != chosen],
        'reason': reason,
    }
    return chosen, report


def manufacture(model, calibration, scheme='auto', pin=None):
    symbol(calibration, 'calibration')
    chosen, strategy = allocate_bay(model, scheme, pin)
    entries = tuple(
        Entry(item.sector, item.name, item.samples.grid(), item.samples.n)
        for item in model.prototypes
    )
    bay = None
    if chosen is not None:
        bay = ResidualBay(
            chosen,
            tuple(
                Residual(item.name, residual_of(item), item.samples.n)
                for item in model.prototypes if item.sector == chosen
            ),
        )
    fingerprint = identity(calibration, entries, bay)
    return Directory(calibration, fingerprint, entries, bay, strategy)


def entry(raw):
    if not isinstance(raw, dict) or set(raw) != {'sector', 'id', 'center', 'support'}:
        raise ValueError('invalid directory entry')
    sector = symbol(raw['sector'], 'sector')
    name = symbol(raw['id'], 'prototype')
    support = raw['support']
    if type(support) is not int or support < 1:
        raise ValueError('invalid training support')
    coords = raw['center']
    if not isinstance(coords, list) or any(type(value) is not int for value in coords):
        raise ValueError('invalid grid center')
    return Entry(sector, name, query_vector(coords), support)


def residual_entry(raw, sector):
    if not isinstance(raw, dict) or set(raw) != {'id', 'numerator', 'denominator'}:
        raise ValueError('invalid residual entry')
    name = symbol(raw['id'], 'prototype')
    denominator = raw['denominator']
    if type(denominator) is not int or denominator < 1:
        raise ValueError('invalid residual denominator')
    numerator = raw['numerator']
    if not isinstance(numerator, list) or len(numerator) != 3 or any(type(value) is not int for value in numerator):
        raise ValueError('stored residual needs three coordinates')
    if any(abs(value) >= denominator for value in numerator):
        raise ValueError('residual numerator outside its support lattice')
    return Residual(name, tuple(numerator), denominator)


def decode_bay(raw, entries):
    if not isinstance(raw, dict) or set(raw) != {'sector', 'entries'}:
        raise ValueError('invalid residual bay')
    sector = symbol(raw['sector'], 'sector')
    rows = raw['entries']
    if not isinstance(rows, list):
        raise ValueError('invalid residual bay entries')
    parsed = tuple(residual_entry(item, sector) for item in rows)
    addresses = [item.prototype for item in parsed]
    if addresses != sorted(set(addresses)):
        raise ValueError('residual bay addresses are repeated or out of order')
    exposed = {item.prototype: item for item in entries if item.sector == sector}
    if not exposed:
        raise ValueError('residual bay refers to an absent sector')
    if set(addresses) != set(exposed):
        raise ValueError('residual bay must cover every prototype in its sector')
    for stored in parsed:
        if stored.denominator != exposed[stored.prototype].samples:
            raise ValueError('residual denominator does not match directory support')
    return ResidualBay(sector, parsed)


def decode(document):
    if not isinstance(document, dict) or document.get('format') not in ('railgrid/1', 'railgrid/2'):
        raise ValueError('unsupported catalogue format')
    calibration = symbol(document.get('calibration'), 'calibration')
    rows = document.get('entries')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 50000:
        raise ValueError('invalid catalogue length')
    entries = tuple(map(entry, rows))
    addresses = [(item.sector, item.prototype) for item in entries]
    if addresses != sorted(set(addresses)):
        raise ValueError('catalogue addresses are repeated or out of order')
    bay = None
    if document.get('format') == 'railgrid/2':
        if 'residual_bay' not in document:
            raise ValueError('invalid residual bay')
        bay = decode_bay(document['residual_bay'], entries)
    elif 'residual_bay' in document:
        raise ValueError('unsupported catalogue format')
    actual = identity(calibration, entries, bay)
    if actual != document.get('fingerprint'):
        raise ValueError('catalogue fingerprint mismatch')
    return Directory(calibration, actual, entries, bay)
