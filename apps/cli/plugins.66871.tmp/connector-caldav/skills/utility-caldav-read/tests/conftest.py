import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


@pytest.fixture
def dav_server():
    class Handler(BaseHTTPRequestHandler):
        def do_REPORT(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.requests.append((self.path, self.headers, body))
            status, data = server.responses[0]
            if len(server.responses) > 1:
                server.responses.pop(0)
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/other/")
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            self.wfile.write(data.encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.url = f"http://127.0.0.1:{server.server_port}/work/"
        server.requests, server.responses = [], []
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
