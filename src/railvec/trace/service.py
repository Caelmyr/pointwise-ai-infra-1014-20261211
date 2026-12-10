from .archive import add_request, credential_row, request_row, vault
from .contracts import Credential, Observation, WorkRequest
from ..survey.service import query_vector, symbol
import json


class Trace:
    def __init__(self, path):
        self.path = path

    def register(self, name, sector, vector, limit):
        name = symbol(name, 'request')
        scope = symbol(sector, 'sector')
        coords = query_vector(vector)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('invalid request limit')
        request = WorkRequest(name, scope, coords, limit)
        with vault(self.path, log=True) as conn:
            add_request(conn, request)
        return request

    def request(self, name):
        with vault(self.path) as conn:
            row = request_row(conn, name)
            vector = row['width'], row['texture'], row['pitch']
            return WorkRequest(row['request'], row['sector'], vector, row['k'])

    def _store(self, conn, request, generation, search, precision):
        add_request(conn, request)
        fields = request.request, generation, search.hits[0].prototype, search.mode
        cursor = conn.execute(
            'INSERT INTO observations(request, generation, winner, mode, precision, fingerprint) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (*fields, precision, search.fingerprint),
        )
        return Observation(cursor.lastrowid, *fields, precision, search.fingerprint)

    def note(self, request, generation, search, precision='auto'):
        if (request.sector, request.target) != (search.sector, search.target):
            raise ValueError('search belongs to a different work request')
        with vault(self.path, log=True) as conn:
            return self._store(conn, request, generation, search, precision)

    def issue(self, request, generation, search, calibration, precision='auto'):
        """Record the observation and pin a review credential for it.

        The credential copies the directory identity (generation, fingerprint,
        calibration), the sector, and the precision mode actually used, so it
        can be replayed after the active directory has moved on.
        """
        if (request.sector, request.target) != (search.sector, search.target):
            raise ValueError('search belongs to a different work request')
        hits = search.hits
        with vault(self.path, log=True) as conn:
            observation = self._store(conn, request, generation, search, precision)
            cursor = conn.execute(
                '''INSERT INTO credentials(request, sector, width, texture, pitch, k, generation,
                    fingerprint, mode, precision, calibration, winner, candidates)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (request.request, request.sector, *request.target, request.limit, generation,
                 search.fingerprint, search.mode, precision, calibration, hits[0].prototype,
                 json.dumps([candidate.prototype for candidate in hits])),
            )
            return observation, self._credential(credential_row(conn, cursor.lastrowid))

    def _credential(self, row):
        return Credential(
            row['sequence'], row['request'], row['sector'],
            (row['width'], row['texture'], row['pitch']), row['k'],
            row['generation'], row['fingerprint'], row['mode'], row['precision'],
            row['calibration'], row['winner'], tuple(json.loads(row['candidates'])),
        )

    def credential(self, sequence):
        if type(sequence) is not int or sequence < 1:
            raise ValueError('invalid review credential')
        with vault(self.path) as conn:
            return self._credential(credential_row(conn, sequence))

    def credentials(self, request=None):
        with vault(self.path) as conn:
            if request is None:
                rows = conn.execute('SELECT * FROM credentials ORDER BY sequence DESC LIMIT 100')
            else:
                request_row(conn, request)
                rows = conn.execute(
                    'SELECT * FROM credentials WHERE request=? ORDER BY sequence DESC LIMIT 100',
                    (request,),
                )
            return [self._credential(row).report() for row in rows]

    def history(self, name):
        with vault(self.path) as conn:
            request_row(conn, name)
            rows = conn.execute('SELECT * FROM observations WHERE request=? ORDER BY sequence DESC LIMIT 100', (name,))
            return [Observation(*row).report() for row in rows]

    def observation(self, sequence):
        with vault(self.path) as conn:
            raw = conn.execute('SELECT * FROM observations WHERE sequence=?', (sequence,)).fetchone()
            if raw is None:
                raise ValueError('unknown observation')
            job = request_row(conn, raw['request'])
            request = WorkRequest(job['request'], job['sector'], (job['width'], job['texture'], job['pitch']), job['k'])
            return {'query': request.report(), 'observed': Observation(*raw).report()}

    def changed(self, request):
        recently = self.history(request)
        changes = []
        for later, earlier in zip(recently, recently[1:]):
            if (later['prototype'], later['mode']) != (earlier['prototype'], earlier['mode']):
                changes.append({
                    'before_observation': earlier['observation'],
                    'after_observation': later['observation'],
                    'previous_prototype': earlier['prototype'],
                    'current_prototype': later['prototype'],
                    'previous_generation': earlier['generation'],
                    'current_generation': later['generation'],
                })
        return {'request': request, 'changes': changes}

    def counts(self):
        with vault(self.path) as conn:
            cursor = conn.execute('''
                SELECT request, COUNT(*) AS observations, COUNT(DISTINCT generation) AS generations
                FROM observations GROUP BY request ORDER BY observations DESC, request
            ''')
            return [dict(row) for row in cursor]

    def compare_observations(self, first, second):
        before = self.observation(first)
        after = self.observation(second)
        if before['query'] != after['query']:
            raise ValueError('observations belong to different requests')
        left, right = before['observed'], after['observed']
        return {'request': left['request'], 'same_prototype': left['prototype'] == right['prototype'],
                'same_generation': left['generation'] == right['generation'], 'before': left, 'after': right}
