from .archive import add_request, request_row, vault
from .contracts import Observation, WorkRequest
from ..survey.service import query_vector, symbol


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

    def note(self, request, generation, search):
        if (request.sector, request.target) != (search.sector, search.target):
            raise ValueError('search belongs to a different work request')
        with vault(self.path, log=True) as conn:
            add_request(conn, request)
            fields = request.request, generation, search.hits[0].prototype, search.mode
            cursor = conn.execute('INSERT INTO observations(request, generation, winner, mode) VALUES (?, ?, ?, ?)', fields)
            return Observation(cursor.lastrowid, *fields)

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
