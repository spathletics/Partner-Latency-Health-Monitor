"""Mock partner server simulating realistic partner behaviors for testing.

Serves four behavior profiles on one port (default 9100):

  /healthy   ~25-35ms, always 200        -> should never alert
  /slowish   ~85-105ms, always 200       -> under warn threshold, no alert
  /degraded  ~450-700ms, always 200      -> trips the p95 critical threshold
  /flaky     ~30% of requests return 503 -> trips the error-rate threshold

The fifth behavior, "down", needs no handler: point a partner at a port
nobody listens on (e.g. 9199) to get connection-refused failures that trip
the consecutive-failures threshold.
"""

import argparse
import random
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockPartnerHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthy":
            self._respond(200, delay_ms=random.uniform(25, 35))
        elif self.path == "/slowish":
            self._respond(200, delay_ms=random.uniform(85, 105))
        elif self.path == "/degraded":
            self._respond(200, delay_ms=random.uniform(450, 700))
        elif self.path == "/flaky":
            if random.random() < 0.30:
                self._respond(503, delay_ms=random.uniform(5, 15))
            else:
                self._respond(200, delay_ms=random.uniform(25, 35))
        else:
            self._respond(404, delay_ms=0)

    def _respond(self, status, delay_ms):
        if delay_ms:
            time.sleep(delay_ms / 1000.0)
        body = b'{"bid": "no-bid"}' if status == 200 else b'{"error": "unavailable"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass  # keep the console quiet; the monitor is the observer here


def main():
    parser = argparse.ArgumentParser(description="Mock partner server")
    parser.add_argument("--port", type=int, default=9100)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), MockPartnerHandler)
    print(f"mock partner server listening on 127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
