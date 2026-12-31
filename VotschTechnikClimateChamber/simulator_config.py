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
    log_level: str = "INFO"

    def __post_init__(self):
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("SIMULATOR_HOST must be non-empty")
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("SIMULATOR_PORT must be in 1..65535")
        vals = (self.initial_temperature, self.initial_setpoint,
                self.minimum_temperature, self.maximum_temperature)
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
            log_level=env.get("SIMULATOR_LOG_LEVEL", "INFO"),
        )
