from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qs, urlsplit

from .queries.distance import MODES


PATHS = ('/healthz', '/routes', '/active', '/nearest', '/review', '/review-credential', '/swaps')


def _precision(query):
    precision = query.get('precision', ['auto'])[0]
    if precision not in MODES:
        raise ValueError('precision must be auto, integer-grid or residual-bay')
    return precision


def dispatch(box, target):
    request = urlsplit(target)
    query = parse_qs(request.query)
    try:
        match request.path:
            case '/healthz':
                return 200, {'status': 'ok'}
            case '/routes':
                return 200, {'GET': PATHS}
            case '/active':
                return 200, box.active()
            case '/swaps':
                return 200, box.swaps()
            case '/nearest':
                return 200, box.nearest(query['sector'][0], tuple(query['v'][0].split(',')),
                                        int(query.get('limit', ['2'])[0]), None, _precision(query))
            case '/review':
                return 200, box.review(query['request'][0])
            case '/review-credential':
                return 200, box.review_credential(int(query['credential'][0]),
                                                  query.get('request', [None])[0])
            case _:
                return 404, {'error': 'unknown path'}
    except KeyError as error:
        return 400, {'error': f'missing query field {error.args[0]}'}
    except ValueError as error:
        return 400, {'error': str(error)}


def serve(box, host, port):
    class Endpoint(BaseHTTPRequestHandler):
        def do_GET(self):
            status, result = dispatch(box, self.path)
            payload = json.dumps(result).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer((host, port), Endpoint) as server:
        server.serve_forever()
