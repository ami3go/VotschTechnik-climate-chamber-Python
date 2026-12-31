"""Bounded, deterministic simulator fault scenarios and watchdog state."""
from __future__ import annotations

import logging
import math
import threading
import time
from typing import Dict, Optional


SCENARIO_FAILURE_CLASSES = {
    "normal": None,
    "slow_heating": "THERMAL_DEVIATION",
    "slow_cooling": "THERMAL_DEVIATION",
    "temperature_overshoot": "THERMAL_OVERSHOOT",
    "setpoint_not_reached": "SETPOINT_TIMEOUT",
    "sensor_stuck_value": "SENSOR_FAULT",
    "sensor_offset": "SENSOR_FAULT",
    "sensor_disconnected": "SENSOR_FAULT",
    "stale_telemetry": "SENSOR_FAULT",
    "communication_timeout": "COMMUNICATION_TIMEOUT",
    "connection_loss": "CONNECTION_LOSS",
    "malformed_response": "PROTOCOL_FAULT",
    "unexpected_chamber_state": "STATE_MISMATCH",
    "recovery_after_communication_loss": "RECOVERY_TEST",
    "recovery_after_sensor_fault": "RECOVERY_TEST",
}

_PARAMETER_KEYS = {
    "normal": set(),
    "slow_heating": {"factor"},
    "slow_cooling": {"factor"},
    "temperature_overshoot": {"bias_rate_c_per_min"},
    "setpoint_not_reached": {"factor"},
    "sensor_stuck_value": {"value"},
    "sensor_offset": {"offset_c"},
    "sensor_disconnected": set(),
    "stale_telemetry": {"value"},
    "communication_timeout": {"delay_seconds"},
    "connection_loss": set(),
    "malformed_response": set(),
    "unexpected_chamber_state": {"forced_run_state"},
    "recovery_after_communication_loss": set(),
    "recovery_after_sensor_fault": set(),
}


def _finite_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s must be numeric" % name)
    if not math.isfinite(float(value)):
        raise ValueError("%s must be finite" % name)
    return float(value)


class ScenarioEngine:
    """Single active scenario with deadline, heartbeat and bounded cleanup."""

    def __init__(self, clock=None):
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._sequence = 0
        self._name = None
        self._parameters = {}
        self._started_at = None
        self._deadline = None
        self._recovery_at = None
        self._heartbeat_at = None
        self._phase = "idle"
        self._failure_class = None
        self._last_result = None
        self._diagnostics = []

    def start(self, name, duration_seconds, parameters=None, now=None):
        with self._lock:
            if name not in SCENARIO_FAILURE_CLASSES:
                raise ValueError("unknown simulator scenario")
            if self._name is not None and self._phase in ("active", "recovered"):
                raise RuntimeError("another simulator scenario is already active")
            duration = _finite_number(duration_seconds, "duration_seconds")
            if not 0.1 <= duration <= 3600:
                raise ValueError("scenario duration must be in 0.1..3600 seconds")
            if parameters is None:
                parameters = {}
            if not isinstance(parameters, dict):
                raise ValueError("scenario parameters must be an object")
            unknown = set(parameters) - _PARAMETER_KEYS[name]
            if unknown:
                raise ValueError("unsupported scenario parameters: %s" % sorted(unknown))
            checked = self._validate_parameters(name, parameters)
            timestamp = self._clock() if now is None else float(now)
            self._sequence += 1
            self._name = name
            self._parameters = checked
            self._started_at = timestamp
            self._deadline = timestamp + duration
            self._recovery_at = (
                timestamp + duration / 2.0
                if name in ("recovery_after_communication_loss", "recovery_after_sensor_fault")
                else None
            )
            self._heartbeat_at = timestamp
            self._phase = "active"
            self._failure_class = SCENARIO_FAILURE_CLASSES[name]
            self._last_result = None
            self._diagnostics = []
            self._event("scenario_started", timestamp)
            return self.snapshot(timestamp)

    @staticmethod
    def _validate_parameters(name, parameters):
        result = dict(parameters)
        if name in ("slow_heating", "slow_cooling"):
            factor = _finite_number(result.get("factor", 0.25), "factor")
            if not 0 < factor < 1:
                raise ValueError("factor must be in (0, 1)")
            result["factor"] = factor
        elif name == "setpoint_not_reached":
            factor = _finite_number(result.get("factor", 0.02), "factor")
            if not 0 < factor <= 0.2:
                raise ValueError("factor must be in (0, 0.2]")
            result["factor"] = factor
        elif name == "temperature_overshoot":
            bias = _finite_number(result.get("bias_rate_c_per_min", 3.0),
                                  "bias_rate_c_per_min")
            if not 0.1 <= bias <= 10:
                raise ValueError("overshoot bias must be in 0.1..10 °C/min")
            result["bias_rate_c_per_min"] = bias
        elif name == "sensor_stuck_value":
            if "value" in result:
                value = _finite_number(result["value"], "value")
                if not -1000 <= value <= 1000:
                    raise ValueError("stuck sensor value outside supported range")
                result["value"] = value
        elif name == "sensor_offset":
            offset = _finite_number(result.get("offset_c", 5.0), "offset_c")
            if not -100 <= offset <= 100:
                raise ValueError("sensor offset must be in -100..100 °C")
            result["offset_c"] = offset
        elif name == "stale_telemetry":
            if "value" in result:
                result["value"] = _finite_number(result["value"], "value")
        elif name == "communication_timeout":
            delay = _finite_number(result.get("delay_seconds", 2.0), "delay_seconds")
            if not 0.5 <= delay <= 10:
                raise ValueError("delay_seconds must be in 0.5..10")
            result["delay_seconds"] = delay
        elif name == "unexpected_chamber_state":
            value = result.get("forced_run_state", False)
            if not isinstance(value, bool):
                raise ValueError("forced_run_state must be boolean")
            result["forced_run_state"] = value
        return result

    def tick(self, now=None):
        with self._lock:
            if self._name is None or self._phase not in ("active", "recovered"):
                return self.snapshot(now)
            timestamp = self._clock() if now is None else float(now)
            if (self._phase == "active" and self._recovery_at is not None
                    and timestamp >= self._recovery_at):
                self._phase = "recovered"
                self._event("recovery_phase_entered", timestamp)
            if timestamp >= self._deadline:
                self._phase = "completed"
                self._last_result = "completed"
                self._event("scenario_deadline_completed", timestamp)
                return self.snapshot(timestamp)
            if timestamp - self._heartbeat_at >= 1.0:
                self._heartbeat_at = timestamp
                self._event("scenario_heartbeat", timestamp)
            return self.snapshot(timestamp)

    def stop(self, now=None):
        with self._lock:
            timestamp = self._clock() if now is None else float(now)
            if self._name is not None and self._phase in ("active", "recovered"):
                self._phase = "cancelled"
                self._last_result = "cancelled"
                self._event("scenario_cancelled", timestamp)
            return self.snapshot(timestamp)

    def snapshot(self, now=None):
        with self._lock:
            timestamp = self._clock() if now is None else float(now)
            active = self._name is not None and self._phase in ("active", "recovered")
            elapsed = 0.0 if self._started_at is None else max(0.0, timestamp - self._started_at)
            remaining = 0.0 if not active else max(0.0, self._deadline - timestamp)
            return {
                "scenario": self._name,
                "active": active,
                "phase": self._phase,
                "sequence": self._sequence,
                "elapsed_seconds": round(elapsed, 3),
                "remaining_seconds": round(remaining, 3),
                "deadline_monotonic": self._deadline,
                "failure_class": self._failure_class,
                "parameters": dict(self._parameters),
                "last_result": self._last_result,
                "heartbeat_at_monotonic": self._heartbeat_at,
                "diagnostics": list(self._diagnostics),
            }

    def _event(self, event, timestamp):
        entry = {"event": event, "monotonic": round(timestamp, 3)}
        self._diagnostics.append(entry)
        self._diagnostics = self._diagnostics[-50:]
        logging.getLogger(__name__).info(
            "scenario_event scenario=%s sequence=%d event=%s",
            self._name, self._sequence, event,
        )
