"""Validated environment configuration for the standalone simulator."""
from __future__ import annotations
import math
import os
from dataclasses import dataclass
from typing import Mapping, Optional

def _integer(env: Mapping[str, str], key: str, default: int) -> int:
    try:
        return int(env.get(key, str(default)).strip(), 10)
    except (TypeError, ValueError):
        raise ValueError("%s must be an integer" % key)

def _boolean(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key, "true" if default else "false").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise ValueError("%s must be a boolean" % key)


def _number(env: Mapping[str, str], key: str, default: float) -> float:
    try:
        value = float(env.get(key, str(default)).strip())
    except (TypeError, ValueError, OverflowError):
        raise ValueError("%s must be numeric" % key)
    if not math.isfinite(value):
        raise ValueError("%s must be finite" % key)
    return value

@dataclass(frozen=True)
class SimulatorConfig:
    host: str = "127.0.0.1"
    port: int = 2049
    initial_temperature: float = 25.0
    initial_setpoint: float = 25.0
    minimum_temperature: float = -40.0
    maximum_temperature: float = 130.0
    output_count: int = 16
    ambient_temperature: float = 22.0
    heating_rate_c_per_min: float = 2.0
    cooling_rate_c_per_min: float = 1.5
    thermal_time_constant_s: float = 300.0
    ambient_coupling_per_min_per_c: float = 0.02
    settle_tolerance_c: float = 0.05
    admin_host: str = "127.0.0.1"
    admin_port: int = 8080
    admin_enable_restart: bool = False
    admin_token: str = ""
    log_level: str = "INFO"

    def __post_init__(self):
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("SIMULATOR_HOST must be non-empty")
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("SIMULATOR_PORT must be in 1..65535")
        vals = (self.initial_temperature, self.initial_setpoint,
                self.minimum_temperature, self.maximum_temperature,
                self.ambient_temperature, self.heating_rate_c_per_min,
                self.cooling_rate_c_per_min, self.thermal_time_constant_s,
                self.ambient_coupling_per_min_per_c, self.settle_tolerance_c)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in vals):
            raise ValueError("thermal settings must be numeric, not boolean")
        if not all(math.isfinite(float(v)) for v in vals):
            raise ValueError("temperature settings must be finite")
        if not self.minimum_temperature < self.maximum_temperature:
            raise ValueError("minimum temperature must be below maximum")
        if not self.minimum_temperature <= self.initial_temperature <= self.maximum_temperature:
            raise ValueError("initial temperature outside configured limits")
        if not self.minimum_temperature <= self.initial_setpoint <= self.maximum_temperature:
            raise ValueError("initial setpoint outside configured limits")
        if type(self.output_count) is not int or not 1 <= self.output_count <= 64:
            raise ValueError("SIMULATOR_OUTPUT_COUNT must be in 1..64")
        if not 0 < self.heating_rate_c_per_min <= 20:
            raise ValueError("SIMULATOR_HEATING_RATE_C_PER_MIN must be in (0, 20]")
        if not 0 < self.cooling_rate_c_per_min <= 20:
            raise ValueError("SIMULATOR_COOLING_RATE_C_PER_MIN must be in (0, 20]")
        if not 10 <= self.thermal_time_constant_s <= 86400:
            raise ValueError("SIMULATOR_THERMAL_TIME_CONSTANT_S must be in 10..86400")
        if not 0 <= self.ambient_coupling_per_min_per_c <= 1:
            raise ValueError("SIMULATOR_AMBIENT_COUPLING_PER_MIN_PER_C must be in 0..1")
        if not 0 < self.settle_tolerance_c <= 5:
            raise ValueError("SIMULATOR_SETTLE_TOLERANCE_C must be in (0, 5]")
        if not isinstance(self.admin_host, str) or not self.admin_host.strip():
            raise ValueError("SIMULATOR_ADMIN_HOST must be non-empty")
        if type(self.admin_port) is not int or not 1 <= self.admin_port <= 65535:
            raise ValueError("SIMULATOR_ADMIN_PORT must be in 1..65535")
        if not isinstance(self.admin_enable_restart, bool):
            raise ValueError("SIMULATOR_ADMIN_ENABLE_RESTART must be boolean")
        if not isinstance(self.admin_token, str) or len(self.admin_token) > 512:
            raise ValueError("SIMULATOR_ADMIN_TOKEN must be a string up to 512 characters")
        if self.log_level.upper() not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            raise ValueError("SIMULATOR_LOG_LEVEL is invalid")

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "SimulatorConfig":
        env = os.environ if environ is None else environ
        return cls(
            host=env.get("SIMULATOR_HOST", "127.0.0.1"),
            port=_integer(env, "SIMULATOR_PORT", 2049),
            initial_temperature=_number(env, "SIMULATOR_INITIAL_TEMPERATURE", 25.0),
            initial_setpoint=_number(env, "SIMULATOR_INITIAL_SETPOINT", 25.0),
            minimum_temperature=_number(env, "SIMULATOR_MIN_TEMPERATURE", -40.0),
            maximum_temperature=_number(env, "SIMULATOR_MAX_TEMPERATURE", 130.0),
            output_count=_integer(env, "SIMULATOR_OUTPUT_COUNT", 16),
            ambient_temperature=_number(env, "SIMULATOR_AMBIENT_TEMPERATURE", 22.0),
            heating_rate_c_per_min=_number(env, "SIMULATOR_HEATING_RATE_C_PER_MIN", 2.0),
            cooling_rate_c_per_min=_number(env, "SIMULATOR_COOLING_RATE_C_PER_MIN", 1.5),
            thermal_time_constant_s=_number(env, "SIMULATOR_THERMAL_TIME_CONSTANT_S", 300.0),
            ambient_coupling_per_min_per_c=_number(env, "SIMULATOR_AMBIENT_COUPLING_PER_MIN_PER_C", 0.02),
            settle_tolerance_c=_number(env, "SIMULATOR_SETTLE_TOLERANCE_C", 0.05),
            admin_host=env.get("SIMULATOR_ADMIN_HOST", "127.0.0.1"),
            admin_port=_integer(env, "SIMULATOR_ADMIN_PORT", 8080),
            admin_enable_restart=_boolean(env, "SIMULATOR_ADMIN_ENABLE_RESTART", False),
            admin_token=env.get("SIMULATOR_ADMIN_TOKEN", ""),
            log_level=env.get("SIMULATOR_LOG_LEVEL", "INFO"),
        )
