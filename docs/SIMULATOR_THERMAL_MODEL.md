# Simulator thermal model contract

## Scope

The model is a deterministic software approximation for GUI/driver development.
It is not a validated physical model of any Vötsch chamber, and its rates do
not represent measured hardware performance. No humidity, pressure or other
environmental channels are fabricated.

## Mathematical model

When the chamber is running, the controller requests a proportional
temperature correction with a configurable time constant:

`requested_control_rate = (setpoint - temperature) * 60 / tau - ambient_drift`

where:

`ambient_drift = ambient_coupling * (ambient_temperature - temperature)`

The actuator command is limited independently for heating and cooling:

`control_rate = clamp(requested_control_rate, -cooling_rate, heating_rate)`

The net chamber temperature rate is:

`net_rate = control_rate + ambient_drift`

and temperature advances by:

`temperature += net_rate * elapsed_seconds / 60`

The model integrates in bounded one-second steps. The public model API also
accepts explicit elapsed time, making unit tests deterministic. Server operation
uses monotonic wall-clock progression. Temperature is clamped to configured
minimum and maximum limits.

When stopped, active regulation is disabled and the chamber passively drifts
toward ambient temperature according to the ambient-coupling coefficient.
START re-enables regulation; STOP disables it deterministically. Restarting the
simulator resets initial state rather than resuming an interrupted operation.

The model snaps to the configured setpoint only inside the configured
settle-tolerance band and only when the actuator has enough headroom to
compensate ambient exchange. Heating and cooling actuator rates are separate
limits; they are not the same as the driver's setpoint gradient values.

## Operating states

- IDLE: simulator has not been started since process initialization.
- RUNNING: active regulation is enabled and no heating/cooling direction is
  currently reported.
- HEATING: active regulation is enabled and measured temperature is below
  setpoint outside the settle band.
- COOLING: active regulation is enabled and measured temperature is above
  setpoint outside the settle band.
- SETPOINT_REACHED: active regulation is enabled and temperature is within the
  configured settle tolerance.
- STOPPED: the simulator has been started and then stopped.
- FAULTED: reserved for explicit simulator fault injection in the scenario stage.

## Digital-output map

Every label below is generated for the software simulator. None of these
outputs claims to correspond to a physical terminal or chamber wiring.

| Output | Name | Behavior |
|---:|---|---|
| 1 | Simulator run state | Set by START/STOP; read by the driver's is_running property |
| 2 | Simulated heating indicator | Model-managed; true while net heating is active |
| 3 | Simulated cooling indicator | Model-managed; true while net cooling is active |
| 4 | Setpoint reached indicator | Model-managed; true while running inside settle tolerance |
| 5 | Simulator fault indicator | Model-managed; reserved for fault injection |
| 6 | Sensor available indicator | Model-managed; true in normal operation |
| 7 | Compressed-air indicator | Manually writable software-only indicator for legacy driver convenience |
| 8 | Dryer indicator | Manually writable software-only indicator for legacy driver convenience |
| 9–16 | Simulated auxiliary output N | Manually writable software-only indicators |

Outputs 2–6 are model-managed and reject manual writes. Outputs 7–16 are
independent in-memory indicators. The default count is 16 and can be changed
from 1 through 64; outputs outside the configured count are rejected.

## Configuration bounds

- Initial and setpoint temperatures must be finite and inside the configured
  minimum/maximum envelope.
- Heating and cooling actuator rates: greater than 0 and at most 20 °C/min.
- Thermal time constant: 10–86400 seconds.
- Ambient coupling: 0–1 per minute per °C.
- Settle tolerance: greater than 0 and at most 5 °C.

Invalid configuration fails startup. Values are software-model parameters,
not physical chamber safety limits or calibration data.
