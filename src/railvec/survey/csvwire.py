from collections.abc import Mapping
import csv
import re

from .contracts import AXES, Sample, Survey

FIELDS = ('sample', 'sector', 'prototype', 'camera', *AXES)
IDENTITY = re.compile(r'[a-z][a-z0-9-]{0,47}')
COORDINATE = re.compile(r'-?(?:0|[1-9][0-9]{0,8})')


def symbol(value, label):
    if not isinstance(value, str) or not IDENTITY.fullmatch(value):
        raise ValueError(f'{label} is invalid')
    return value


def coordinate(value, label):
    if type(value) is int and abs(value) < 10**9:
        return value
    if isinstance(value, str) and COORDINATE.fullmatch(value):
        return int(value)
    raise ValueError(f'{label} must be a signed sub-billion coordinate')


def sample(row):
    if not isinstance(row, Mapping) or set(row) != set(FIELDS):
        raise ValueError('survey fields do not match export format')
    return Sample(
        symbol(row['sample'], 'sample'),
        symbol(row['sector'], 'sector'),
        symbol(row['prototype'], 'prototype'),
        symbol(row['camera'], 'camera'),
        tuple(coordinate(row[key], key) for key in AXES),
    )


def unpack(source, label):
    parser = csv.DictReader(source, strict=True)
    columns = parser.fieldnames
    if columns is None or len(columns) != len(FIELDS) or set(columns) != set(FIELDS):
        raise ValueError('missing or duplicate header fields')
    rows = []
    try:
        for raw in parser:
            try:
                rows.append(sample(raw))
            except ValueError as error:
                raise ValueError(f'{label} line {parser.line_num}: {error}') from error
    except csv.Error as error:
        raise ValueError(f'{label} line {parser.line_num}: {error}') from error
    return Survey(label, tuple(rows))