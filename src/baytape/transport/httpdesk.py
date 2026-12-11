import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from ..handoff.contracts import Conflict, Missing
from ..handoff.service import Desk
from .contracts import ACTIONS, MAX_BODY, Reply


def route(path):
    endpoint = urlsplit(path).path
    if endpoint.startswith('/api/') and endpoint[5:] in ACTIONS:
        return endpoint[5:]
    return None


def dispatch(db, method, path, data=None):
    path = urlsplit(path).path
    if path == '/healthz' and method == 'GET':
        return Reply(200, {'state': 'ready'})
    if path == '/routes' and method == 'GET':
        return Reply(200, {'post': [f'/api/{name}' for name in ACTIONS]})
    action = route(path)
    if action is None:
        return Reply(404, {'error': 'unknown route'})
    if method != 'POST':
        return Reply(405, {'error': 'desk actions require POST'})
    try:
        desk = Desk(db)
        try:
            return Reply(200, desk.apply(action, data))
        finally:
            desk.close()
    except Missing as error:
        return Reply(404, {'error': str(error)})
    except Conflict as error:
        return Reply(409, {'error': str(error)})
    except ValueError as error:
        return Reply(422, {'error': str(error)})
    except sqlite3.OperationalError:
        return Reply(503, {'error': 'desk temporarily unavailable'})


def handler(db):
    class AudioDeskHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def setup(self):
            self.request.settimeout(8.0)
            super().setup()

        def respond(self, reply):
            body = json.dumps(reply.body).encode('utf-8')
            self.send_response(reply.status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.respond(dispatch(db, 'GET', self.path))

        def do_POST(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                self.respond(Reply(400, {'error': 'invalid content length'}))
                return
            if not 0 < length <= MAX_BODY:
                self.respond(Reply(413, {'error': 'unsupported request size'}))
                return
            media = self.headers.get_content_type()
            if media != 'application/json':
                self.respond(Reply(415, {'error': 'expected JSON content type'}))
                return
            try:
                content = self.rfile.read(length)
                if len(content) != length:
                    self.respond(Reply(400, {'error': 'incomplete JSON body'}))
                    return
                value = json.loads(content)
            except TimeoutError:
                self.respond(Reply(408, {'error': 'request body timed out'}))
                self.close_connection = True
                return
            except (ValueError, UnicodeError):
                self.respond(Reply(400, {'error': 'invalid JSON'}))
                return
            self.respond(dispatch(db, 'POST', self.path, value))

    return AudioDeskHandler


def serve(db, host, port):
    with ThreadingHTTPServer((host, port), handler(db)) as server:
        server.serve_forever()
