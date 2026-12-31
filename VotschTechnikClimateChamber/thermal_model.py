"""Deterministic first-order thermal model for the software chamber."""
from __future__ import annotations

import math
import time


class ThermalModel:
    """Rate-limited first-order chamber model with ambient heat exchange."""

    def __init__(self, *, temperature_c=25.0, setpoint_c=25.0,
                 ambient_temperature_c=22.0, minimum_temperature_c=-40.0,
                 maximum_temperature_c=130.0, heating_rate_c_per_min=2.0,
                 cooling_rate_c_per_min=1.5, thermal_time_constant_s=300.0,
                 ambient_coupling_per_min_per_c=0.02,
                 settle_tolerance_c=0.05):
        numbers = (
            temperature_c, setpoint_c, ambient_temperature_c,
            minimum_temperature_c, maximum_temperature_c,
            heating_rate_c_per_min, cooling_rate_c_per_min,
            thermal_time_constant_s, ambient_coupling_per_min_per_c,
            settle_tolerance_c,
        )
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               for value in numbers):
            raise ValueError("thermal model parameters must be numeric, not boolean")
        if not all(math.isfinite(float(value)) for value in numbers):
            raise ValueError("thermal model parameters must be finite")
        if not minimum_temperature_c < maximum_temperature_c:
            raise ValueError("minimum temperature must be below maximum")
        if not minimum_temperature_c <= temperature_c <= maximum_temperature_c:
            raise ValueError("initial temperature outside model limits")
        if not minimum_temperature_c <= setpoint_c <= maximum_temperature_c:
            raise ValueError("setpoint outside model limits")
        if not 0 < heating_rate_c_per_min <= 20:
            raise ValueError("heating rate must be in (0, 20] °C/min")
        if not 0 < cooling_rate_c_per_min <= 20:
            raise ValueError("cooling rate must be in (0, 20] °C/min")
        if not 10 <= thermal_time_constant_s <= 86400:
            raise ValueError("thermal time constant must be in 10..86400 seconds")
        if not 0 <= ambient_coupling_per_min_per_c <= 1:
            raise ValueError("ambient coupling must be in 0..1 per minute per °C")
        if not 0 < settle_tolerance_c <= 5:
            raise ValueError("settle tolerance must be in (0, 5] °C")
        self.temperature_c = float(temperature_c)
        self.setpoint_c = float(setpoint_c)
        self.ambient_temperature_c = float(ambient_temperature_c)
        self.minimum_temperature_c = float(minimum_temperature_c)
        self.maximum_temperature_c = float(maximum_temperature_c)
        self.heating_rate_c_per_min = float(heating_rate_c_per_min)
        self.cooling_rate_c_per_min = float(cooling_rate_c_per_min)
        self.thermal_time_constant_s = float(thermal_time_constant_s)
        self.ambient_coupling_per_min_per_c = float(ambient_coupling_per_min_per_c)
        self.settle_tolerance_c = float(settle_tolerance_c)
        self.running = False
        self.disturbance_rate_c_per_min = 0.0
        self.last_rate_c_per_min = 0.0
        self._last_update = time.monotonic()

    @property
    def setpoint_reached(self):
        return abs(self.setpoint_c - self.temperature_c) <= self.settle_tolerance_c

    def advance(self, elapsed_seconds=None):
        """Advance by explicit elapsed seconds or monotonic wall time."""
        if elapsed_seconds is None:
            now = time.monotonic()
            elapsed = max(0.0, now - self._last_update)
            self._last_update = now
        else:
            if (isinstance(elapsed_seconds, bool) or
                    not isinstance(elapsed_seconds, (int, float)) or
                    not math.isfinite(elapsed_seconds) or elapsed_seconds < 0):
                raise ValueError("elapsed_seconds must be finite and non-negative")
            elapsed = float(elapsed_seconds)
            self._last_update = time.monotonic()
        remaining = elapsed
        while remaining > 0:
            step = min(1.0, remaining)
            self._step(step)
            remaining -= step
        return self.last_rate_c_per_min

    def _step(self, elapsed_seconds):
        ambient_drift = self.ambient_coupling_per_min_per_c * (
            self.ambient_temperature_c - self.temperature_c
        )
        if self.running:
            error = self.setpoint_c - self.temperature_c
            if (abs(error) <= self.settle_tolerance_c and
                    abs(ambient_drift) <= min(
                        self.heating_rate_c_per_min, self.cooling_rate_c_per_min) and
                    abs(self.disturbance_rate_c_per_min) <= 0.001):
                self.temperature_c = self.setpoint_c
                self.last_rate_c_per_min = 0.0
                return
            requested_control_rate = (
                error * 60.0 / self.thermal_time_constant_s - ambient_drift
            )
            control_rate = max(
                -self.cooling_rate_c_per_min,
                min(self.heating_rate_c_per_min, requested_control_rate),
            )
            net_rate = control_rate + ambient_drift + self.disturbance_rate_c_per_min
        else:
            net_rate = ambient_drift
        self.temperature_c += net_rate * elapsed_seconds / 60.0
        self.temperature_c = max(
            self.minimum_temperature_c,
            min(self.maximum_temperature_c, self.temperature_c),
        )
        self.last_rate_c_per_min = net_rate
        if (self.running and self.setpoint_reached and
                abs(ambient_drift) <= min(
                    self.heating_rate_c_per_min, self.cooling_rate_c_per_min) and
                abs(self.disturbance_rate_c_per_min) <= 0.001):
            self.temperature_c = self.setpoint_c
            self.last_rate_c_per_min = 0.0
