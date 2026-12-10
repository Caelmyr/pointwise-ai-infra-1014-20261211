from hashlib import sha256
import json

from .contracts import Directory, Entry
from ..survey.service import query_vector, symbol


def identity(calibration, rows):
    envelope = {'calibration': calibration, 'entries': [row.row() for row in rows]}
    canonical = json.dumps(envelope, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return sha256(canonical.encode()).hexdigest()


def manufacture(model, calibration):
    symbol(calibration, 'calibration')
    entries = tuple(
        Entry(item.sector, item.name, item.samples.grid(), item.samples.n)
        for item in model.prototypes
    )
    return Directory(calibration, identity(calibration, entries), entries)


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


def decode(document):
    if not isinstance(document, dict) or document.get('format') != 'railgrid/1':
        raise ValueError('unsupported catalogue format')
    calibration = symbol(document.get('calibration'), 'calibration')
    rows = document.get('entries')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 50000:
        raise ValueError('invalid catalogue length')
    entries = tuple(map(entry, rows))
    addresses = [(item.sector, item.prototype) for item in entries]
    if addresses != sorted(set(addresses)):
        raise ValueError('catalogue addresses are repeated or out of order')
    actual = identity(calibration, entries)
    if actual != document.get('fingerprint'):
        raise ValueError('catalogue fingerprint mismatch')
    return Directory(calibration, actual, entries)