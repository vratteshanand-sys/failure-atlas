"""Local Failure Atlas HTTP server."""

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
from threading import BoundedSemaphore

from engine import ModelError, demo, require, simulate

STATIC = Path(__file__).with_name("static")
LIMIT = 128 * 1024
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/browser-engine.js": ("browser-engine.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def compare(payload):
    require(isinstance(payload, dict), "Provide baseline, proposal, and faults.")
    require(payload.keys() == {"baseline", "proposal", "faults"}, "Use only baseline, proposal, and faults.")
    faults = payload.get("faults")
    baseline = simulate(payload.get("baseline"), faults)
    proposal = simulate(payload.get("proposal"), faults)
    evidence = {key: payload[key] for key in ("baseline", "proposal", "faults")}
    canonical = json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {
        "engine": "1.0.0", "model_digest": hashlib.sha256(canonical.encode()).hexdigest(),
        "evidence": evidence, "baseline": baseline, "proposal": proposal,
    }


def reject_constant(_):
    raise ValueError("Nonfinite JSON number")


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 64

    def __init__(self, address, handler):
        self.slots = BoundedSemaphore(32)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, data):
        self.send(status, json.dumps(data, allow_nan=False).encode(), "application/json")

    def authority_ok(self):
        expected = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get_all("Host") != [expected]:
            self.json(403, {"error": "Use the server's loopback address."})
            return False
        return True

    def do_GET(self):
        if not self.authority_ok():
            return
        if self.path == "/api/demo":
            self.json(200, demo())
        elif self.path in ASSETS:
            name, content_type = ASSETS[self.path]
            self.send(200, (STATIC / name).read_bytes(), content_type)
        else:
            self.json(404, {"error": "Route not found."})

    def do_POST(self):
        if not self.authority_ok():
            return
        if self.path != "/api/compare":
            return self.json(404, {"error": "Route not found."})
        if self.headers.get_all("Origin") != [f"http://127.0.0.1:{self.server.server_port}"]:
            return self.json(403, {"error": "Run simulations from the local app."})
        if self.headers.get_content_type() != "application/json":
            return self.json(415, {"error": "Use application/json."})
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
            return self.json(400, {"error": "Provide a single Content-Length."})
        length = self.headers.get("Content-Length")
        if not length or not length.isascii() or not length.isdecimal() or len(length) > 9:
            return self.json(400, {"error": "Invalid Content-Length."})
        if int(length) > LIMIT:
            return self.json(413, {"error": "The model exceeds 128 KiB."})
        try:
            raw = self.rfile.read(int(length))
            if len(raw) != int(length):
                return self.json(400, {"error": "Incomplete request body."})
            payload = json.loads(raw, parse_constant=reject_constant)
            result = compare(payload)
        except socket.timeout:
            return self.json(408, {"error": "Request body timed out."})
        except ModelError as exc:
            return self.json(400, {"error": str(exc)})
        except (ValueError, RecursionError, UnicodeError):
            return self.json(400, {"error": "Provide a valid JSON model."})
        self.json(200, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with LocalServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Failure Atlas → http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
