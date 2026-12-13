"""HTTP API; localhost default, Bearer authentication required off-loopback."""
from __future__ import annotations
import hmac
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from .analysis import analyze, capital_flows
from .broker import Trading212ReadOnly
from .models import Snapshot
from .robot import PaperRobot
from .store import Store


class Application:
    def __init__(self, db_path=None):
        self.store = Store(db_path or os.getenv("GT_DB_PATH", "gt_aisistem.sqlite3"))
        self.robot = PaperRobot(self.store, initial_equity=float(os.getenv("GT_DEMO_EQUITY", "1000")))
        self.broker = Trading212ReadOnly()


class Handler(BaseHTTPRequestHandler):
    app = Application()
    server_version = "GTAISistem/2"

    def log_message(self, fmt, *args):
        return

    def authenticated(self):
        token = os.getenv("GT_API_TOKEN", "")
        if not token:
            return self.client_address[0] in {"127.0.0.1", "::1"}
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + token
        return hmac.compare_digest(supplied.encode(), expected.encode())

    def send_json(self, status, value):
        payload = json.dumps(value, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def body(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 0 or size > 1_000_000:
                raise ValueError("request body size invalid")
            content_type = self.headers.get("Content-Type", "application/json").split(";", 1)[0].strip().lower()
            if size and content_type != "application/json":
                raise ValueError("Content-Type must be application/json")
            return json.loads(self.rfile.read(size) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("invalid JSON request body") from exc

    def authorized(self):
        if self.authenticated():
            return True
        self.send_json(401, {"error": "authentication required; use Bearer token"})
        return False

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            # Static UI contains no account data; API authorization remains unchanged.
            payload = Path(__file__).with_name("dashboard.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(payload)
            return
        if path != "/api/health" and not self.authorized():
            return
        try:
            if path == "/api/health":
                return self.send_json(200, {"status": "ok", "version": "2.0.0"})
            if path == "/api/dashboard":
                return self.send_json(200, {"robot": self.app.robot.status(), "broker": self.app.broker.status(),
                    "positions": self.app.store.open_positions(), "recent_decisions": self.app.store.rows("decisions")[:20],
                    "recent_events": self.app.store.rows("events")[:20]})
            if path == "/api/robot/status":
                return self.send_json(200, self.app.robot.status())
            if path == "/api/positions":
                return self.send_json(200, self.app.store.rows("positions"))
            if path == "/api/decisions":
                return self.send_json(200, self.app.store.rows("decisions")[:100])
            if path.startswith("/api/broker/"):
                resource = path.rsplit("/", 1)[-1]
                return self.send_json(200, {"account": self.app.broker.account, "mode": "read-only", "data": self.app.broker.get(resource)})
            return self.send_json(404, {"error": "endpoint not found"})
        except (ValueError, KeyError) as exc:
            return self.send_json(400, {"error": str(exc)})
        except RuntimeError as exc:
            return self.send_json(503, {"error": str(exc)})

    def do_POST(self):
        if not self.authorized():
            return
        path = urlparse(self.path).path
        try:
            data = self.body()
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            if path == "/api/market/snapshot":
                snapshot = Snapshot.from_dict(data)
                self.app.store.save_snapshot(snapshot)
                return self.send_json(201, {"stored": True, "instrument": snapshot.instrument, "source": snapshot.source})
            if path == "/api/analysis":
                return self.send_json(200, analyze(Snapshot.from_dict(data)))
            if path == "/api/capital-flows":
                return self.send_json(200, capital_flows(data.get("flows", [])))
            if path == "/api/robot/start":
                self.app.robot.start()
                self.app.robot.start_worker()
                return self.send_json(200, self.app.robot.status())
            if path == "/api/robot/stop":
                return self.send_json(200, self.app.robot.stop(emergency=bool(data.get("emergency", False))))
            if path == "/api/robot/tick":
                return self.send_json(200, self.app.robot.tick(str(data["instrument"])))
            return self.send_json(404, {"error": "endpoint not found"})
        except (ValueError, KeyError) as exc:
            return self.send_json(400, {"error": str(exc)})
        except RuntimeError as exc:
            return self.send_json(503, {"error": str(exc)})


def serve(host=None, port=None):
    host = host or os.getenv("GT_HOST", "127.0.0.1")
    port = int(port or os.getenv("GT_PORT", "8080"))
    if host not in {"127.0.0.1", "::1", "localhost"} and not os.getenv("GT_API_TOKEN"):
        raise RuntimeError("GT_API_TOKEN must be configured before binding beyond loopback")
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"GT AI System V2 listening on http://{host}:{port} (paper trading only)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
