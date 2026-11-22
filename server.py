"""Local dashboard server. API secrets and collector source are not web-served."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
import errno
import json
import os

ROOT = Path(__file__).resolve().parent
HOST = '127.0.0.1'
DEFAULT_PORT = 8000


def load_env_value(name):
    """Read one local .env value without exposing the file through HTTP."""
    env_path = ROOT / '.env'
    if not env_path.is_file():
        return ''
    for line in env_path.read_text(encoding='utf-8').splitlines():
        if line.startswith(f'{name}='):
            return line.split('=', 1)[1].strip()
    return ''


def configured_port():
    raw = os.environ.get('PORT', str(DEFAULT_PORT))
    try:
        port = int(raw)
    except ValueError as error:
        raise SystemExit(f'ERROR: PORT must be an integer, got {raw!r}.') from error
    if not 1 <= port <= 65535:
        raise SystemExit(f'ERROR: PORT must be between 1 and 65535, got {port}.')
    return port


class DashboardHandler(SimpleHTTPRequestHandler):
    def allowed_path(self):
        path = unquote(urlsplit(self.path).path)
        parts = Path(path).parts
        allowed = path in ('/', '/index.html', '/favicon.ico', '/config.js') or path.startswith(('/assets/', '/data/', '/dev/'))
        if not allowed or '..' in parts or any(part.startswith('.') for part in parts):
            return False
        return True

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == '/config.js':
            key = load_env_value('KAKAO_JS_KEY')
            payload = 'window.DEUNGGI_CONFIG = ' + json.dumps({'KAKAO_JS_KEY': key}) + ';\n'
            encoded = payload.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(encoded)
            return
        if not self.allowed_path():
            self.send_error(404)
            return
        super().do_GET()

    def do_HEAD(self):
        if not self.allowed_path():
            self.send_error(404)
            return
        super().do_HEAD()

    def list_directory(self, path):
        self.send_error(404)
        return None


if __name__ == '__main__':
    port = configured_port()
    handler = partial(DashboardHandler, directory=str(ROOT))
    try:
        server = ThreadingHTTPServer((HOST, port), handler)
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            raise SystemExit(f'ERROR: {HOST}:{port} is already in use. Set PORT to an available port.') from error
        raise
    with server:
        print(f'등기등기: http://127.0.0.1:{port}/')
        print(f'등기등기: http://localhost:{port}/')
        print('종료: Ctrl+C', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('\n서버를 종료합니다.')
