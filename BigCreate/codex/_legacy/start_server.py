from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = 8000

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

print(f'Camera page: http://localhost:{PORT}/index.html')
print('Press Ctrl+C to stop.')
ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
