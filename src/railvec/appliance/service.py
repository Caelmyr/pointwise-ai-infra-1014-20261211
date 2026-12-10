import json

from .bank import cartridge, device, engage, installed
from .contracts import Cartridge
from ..directory.service import unpack as decode


def _summary(row, directory, current):
    scopes = sorted({entry.sector for entry in directory.entries})
    return Cartridge(row['generation'], row['label'], row['digest'], row['generation'] == current,
                     len(directory.entries), tuple(scopes), directory.precision(),
                     None if directory.bay is None else directory.bay.sector)


class Appliance:
    def __init__(self, filename):
        self.filename = filename

    def install(self, directory):
        with device(self.filename, change=True) as conn:
            prior = installed(conn)
            current = None if prior is None else prior['generation']
            row = conn.execute('SELECT * FROM cartridges WHERE digest=?', (directory.fingerprint,)).fetchone()
            if row is None:
                cursor = conn.execute(
                    'INSERT INTO cartridges(label, digest, document) VALUES (?, ?, ?)',
                    (directory.calibration, directory.fingerprint, json.dumps(directory.document())),
                )
                row = cartridge(conn, cursor.lastrowid)
            engage(conn, row['generation'], current)
            return _summary(row, directory, row['generation'])

    def rollback(self, generation):
        with device(self.filename, change=True) as conn:
            row = cartridge(conn, generation)
            prior = installed(conn)
            current = None if prior is None else prior['generation']
            directory = decode(json.loads(row['document']))
            engage(conn, generation, current)
            return _summary(row, directory, generation)

    def snapshot(self, generation=None):
        with device(self.filename) as conn:
            prior = installed(conn)
            if prior is None:
                raise ValueError('no cartridge installed')
            current = prior['generation']
            row = cartridge(conn, current if generation is None else generation)
            directory = decode(json.loads(row['document']))
            return _summary(row, directory, current), directory

    def swaps(self):
        with device(self.filename) as conn:
            cursor = conn.execute('SELECT seq, previous, generation FROM swaps ORDER BY seq DESC LIMIT 200')
            return [dict(row) for row in cursor]

    def installed_generations(self, first=1, limit=40):
        if type(first) is not int or first < 1:
            raise ValueError('invalid starting generation')
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('invalid page size')
        with device(self.filename) as conn:
            current = installed(conn)
            if current is None:
                return []
            cursor = conn.execute(
                'SELECT * FROM cartridges WHERE generation>=? ORDER BY generation LIMIT ?',
                (first, limit),
            )
            return [_summary(row, decode(json.loads(row['document'])), current['generation']) for row in cursor]

    def use_counts(self):
        with device(self.filename) as conn:
            rows = conn.execute('''
                SELECT c.generation, c.label, c.digest, COUNT(s.seq) AS engagements,
                    MIN(s.seq) AS first_engagement, MAX(s.seq) AS last_engagement
                FROM cartridges AS c LEFT JOIN swaps AS s ON s.generation = c.generation
                GROUP BY c.generation ORDER BY c.generation
            ''')
            return [dict(row) for row in rows]

    def engaged(self, generation):
        with device(self.filename) as conn:
            cartridge(conn, generation)
            rows = conn.execute(
                'SELECT seq, previous FROM swaps WHERE generation=? ORDER BY seq',
                (generation,),
            )
            return [dict(row) for row in rows]
