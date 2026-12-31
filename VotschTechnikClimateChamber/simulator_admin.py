"""Loopback-oriented HTTP administration API for simulator-only controls."""
from __future__ import annotations

import hmac
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


MAX_ADMIN_BODY_BYTES = 8192


class _AdminHandler(BaseHTTPRequestHandler):
    server_version = "VotschSimulatorAdmin/1.0"

    def _authorized(self):
        token = self.server.admin_token
        if not token:
            return True
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + token
        return hmac.compare_digest(supplied, expected)

    def _send_json(self, status, payload):
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json(self):
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return {}

        try:
            length = int(raw_length)
        except ValueError:
            raise ValueError("invalid Content-Length")
        if not 0 <= length <= MAX_ADMIN_BODY_BYTES:
            raise OverflowError("admin request body exceeds 8192 bytes")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ValueError("request body must be valid JSON")
        if not isinstance(payload, dict):
            raise ValueError("request body must be a JSON object")
        return payload

    def do_GET(self):
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return
        if self.path == "/health":
            self._send_json(200, {
                "status": "ready",
                "identity": "SIMULATED LABEVENT SOFTWARE SIMULATOR",
                "serial": "SIM-SIMPAC-0001",
                "restart_count": self.server.restart_count,
                "restart": self.server.restart_status(),
                "scenario": self.server.state.scenario_snapshot(),
            })
            return
        if self.path == "/v1/scenario":
            self._send_json(200, self.server.state.scenario_snapshot())
            return
        if self.path == "/v1/scenarios":
            from .scenario import SCENARIO_FAILURE_CLASSES
            self._send_json(200, {
                "scenarios": [
                    {"name": name, "failure_class": failure_class}
                    for name, failure_class in SCENARIO_FAILURE_CLASSES.items()
                ] + [{"name": "simulator_restart", "failure_class": "SERVICE_RESTART"}]
            })
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return
        try:
            payload = self._read_json()
            if self.path == "/v1/scenarios/start":
                name = payload.get("name")
                if name == "simulator_restart":
                    self.server.request_restart()
                    self._send_json(202, {
                        "scenario": name,
                        "status": "restart_requested",
                        "restart_count": self.server.restart_count,
                    })
                    return
                duration = payload.get("duration_seconds", 60.0)
                parameters = payload.get("parameters", {})
                result = self.server.state.start_scenario(name, duration, parameters)
                self._send_json(202, result)
                return
            if self.path == "/v1/scenarios/stop":
                self._send_json(200, self.server.state.stop_scenario())
                return
            if self.path == "/v1/restart":
                self.server.request_restart()
                self._send_json(202, {
                    "status": "restart_requested",
                    "restart_count": self.server.restart_count,
                })
                return
            self._send_json(404, {"error": "not found"})
        except PermissionError as exc:
            self._send_json(403, {"error": str(exc)})
        except RuntimeError as exc:
            self._send_json(409, {"error": str(exc)})
        except OverflowError as exc:
            self._send_json(413, {"error": str(exc)})
        except (TypeError, ValueError) as exc:
            self._send_json(400, {"error": str(exc)})

    def log_message(self, fmt, *args):
        logging.getLogger(__name__).info(
            "simulator_admin_request client=%s message=%s",
            self.client_address[0], fmt % args,
        )


class SimulatorAdminServer(ThreadingHTTPServer):
    """Separate simulator-control interface; never shares S!MPAC commands."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host, port, state, *, enable_restart=False, admin_token=None):
        self.state = state
        self.enable_restart = bool(enable_restart)
        self.admin_token = admin_token or ""
        self.restart_event = threading.Event()
        self.restart_lock = threading.RLock()
        self.restart_count = 0
        self.restart_in_progress = False
        self.restart_phase = "idle"
        self.restart_started_at = None
        self.restart_deadline = None
        self.restart_heartbeat_at = None
        self.restart_error = None
        super().__init__((host, port), _AdminHandler)

    def request_restart(self):
        if not self.enable_restart:
            raise PermissionError("simulator restart API is disabled")
        with self.restart_lock:
            if self.restart_in_progress:
                raise RuntimeError("simulator restart is already in progress")
            now = time.monotonic()
            self.restart_in_progress = True
            self.restart_phase = "requested"
            self.restart_started_at = now
            self.restart_deadline = now + 3.0
            self.restart_heartbeat_at = now
            self.restart_error = None
            self.restart_event.set()
        logging.getLogger(__name__).warning("simulator_restart_requested")

    def restart_heartbeat(self):
        if self.restart_in_progress:
            self.restart_heartbeat_at = __import__("time").monotonic()
            logging.getLogger(__name__).info("simulator_restart_heartbeat phase=%s",
                                             self.restart_phase)

    def complete_restart(self):
        with self.restart_lock:
            self.restart_count += 1
            self.restart_phase = "completed"
            self.restart_in_progress = False
            self.restart_error = None
            self.restart_event.clear()
            count = self.restart_count
        logging.getLogger(__name__).warning(
            "simulator_restart_completed restart_count=%d", count
        )

    def fail_restart(self, message):
        with self.restart_lock:
            self.restart_phase = "failed"
            self.restart_in_progress = False
            self.restart_error = str(message)[:300]
            self.restart_event.clear()
            error = self.restart_error
        logging.getLogger(__name__).error("simulator_restart_failed reason=%s", error)

    def restart_status(self):
        with self.restart_lock:
            return {
                "phase": self.restart_phase,
                "in_progress": self.restart_in_progress,
                "started_at_monotonic": self.restart_started_at,
                "deadline_monotonic": self.restart_deadline,
                "heartbeat_at_monotonic": self.restart_heartbeat_at,
                "failure_class": ("SERVICE_RESTART_TIMEOUT" if self.restart_phase == "failed" else
                                 "SERVICE_RESTART" if self.restart_phase in ("requested", "completed") else None),
                "error": self.restart_error,
            }
