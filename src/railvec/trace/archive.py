from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS work_requests (
    request TEXT PRIMARY KEY,
    sector TEXT NOT NULL,
    width INTEGER NOT NULL,
    texture INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    k INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    sequence INTEGER PRIMARY KEY,
    request TEXT NOT NULL REFERENCES work_requests (request),
    generation INTEGER NOT NULL,
    winner TEXT NOT NULL,
    mode TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS lookup_observations ON observations(request, sequence DESC);
CREATE TABLE IF NOT EXISTS credentials (
    sequence INTEGER PRIMARY KEY,
    request TEXT NOT NULL REFERENCES work_requests (request),
    sector TEXT NOT NULL,
    width INTEGER NOT NULL,
    texture INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    k INTEGER NOT NULL,
    generation INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    mode TEXT NOT NULL,
    precision TEXT NOT NULL,
    calibration TEXT NOT NULL,
    winner TEXT NOT NULL,
    candidates TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS lookup_credentials ON credentials(request, sequence DESC);
"""


def _columns(connection, table):
    return {row['name'] for row in connection.execute(f'PRAGMA table_info({table})')}


def migrate(connection):
    """Add columns introduced after the original device image.

    Existing installations keep their observations; new columns get a neutral
    default so old rows remain readable.
    """
    missing = {'precision': "TEXT NOT NULL DEFAULT 'auto'", 'fingerprint': "TEXT NOT NULL DEFAULT ''"}
    present = _columns(connection, 'observations')
    for name, declaration in missing.items():
        if name not in present:
            connection.execute(f'ALTER TABLE observations ADD COLUMN {name} {declaration}')


@contextmanager
def vault(filename, log=False):
    path = Path(filename)
    path.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        connection.executescript(SCHEMA)
        migrate(connection)
        connection.execute('BEGIN IMMEDIATE' if log else 'BEGIN')
        with connection:
            yield connection


def request_row(connection, key):
    result = connection.execute('SELECT * FROM work_requests WHERE request=?', (key,)).fetchone()
    if result is None:
        raise ValueError('unknown work request')
    return result


def add_request(connection, item):
    fields = item.request, item.sector, *item.target, item.limit
    connection.execute('INSERT OR IGNORE INTO work_requests VALUES (?, ?, ?, ?, ?, ?)', fields)
    if tuple(request_row(connection, item.request)) != fields:
        raise ValueError('work request key already has different query')


def credential_row(connection, sequence):
    result = connection.execute('SELECT * FROM credentials WHERE sequence=?', (sequence,)).fetchone()
    if result is None:
        raise ValueError('unknown review credential')
    return result
