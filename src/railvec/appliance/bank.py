from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS cartridges (
    generation INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    digest TEXT NOT NULL UNIQUE,
    document TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS active_slot (
    slot INTEGER PRIMARY KEY CHECK (slot = 0),
    generation INTEGER NOT NULL REFERENCES cartridges (generation)
);
CREATE TABLE IF NOT EXISTS swaps (
    seq INTEGER PRIMARY KEY,
    previous INTEGER REFERENCES cartridges (generation),
    generation INTEGER NOT NULL REFERENCES cartridges (generation)
);
"""


@contextmanager
def device(path, change=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA journal_mode=WAL')
        connection.executescript(SCHEMA)
        connection.execute('BEGIN IMMEDIATE' if change else 'BEGIN')
        with connection:
            yield connection


def installed(connection):
    return connection.execute('SELECT generation FROM active_slot WHERE slot=0').fetchone()


def cartridge(connection, generation):
    row = connection.execute('SELECT * FROM cartridges WHERE generation=?', (generation,)).fetchone()
    if row is None:
        raise ValueError('unknown cartridge generation')
    return row


def engage(connection, generation, current):
    if generation == current:
        return
    connection.execute(
        'INSERT INTO active_slot VALUES (0, ?) ON CONFLICT(slot) DO UPDATE SET generation=excluded.generation',
        (generation,),
    )
    connection.execute('INSERT INTO swaps(previous, generation) VALUES (?, ?)', (current, generation))