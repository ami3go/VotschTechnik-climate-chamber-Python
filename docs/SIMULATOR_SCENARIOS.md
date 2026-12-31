# Simulator scenario and fault-injection contract

## Control-plane separation

Fault injection is controlled only through the separate HTTP administration
service (default TCP/8080). It is not encoded as a S!MPAC command and cannot be
issued through the public chamber driver. The S!MPAC endpoint continues to
serve the normal protocol, or the explicitly injected protocol fault, only.

The Compose deployment publishes administration on 127.0.0.1:8080 by default.
An optional bearer token is configured with SIMULATOR_ADMIN_TOKEN. The
simulator restart action is controlled by SIMULATOR_ADMIN_ENABLE_RESTART.

## HTTP API

- GET /health — admin readiness, simulator identity, restart count and scenario.
- GET /v1/scenarios — supported names and failure classes.
- GET /v1/scenario — active scenario, phase, elapsed/remaining time, heartbeat,
  parameters and bounded diagnostic history.
- POST /v1/scenarios/start — JSON object with name, duration_seconds and
  optional parameters.
- POST /v1/scenarios/stop — cancel the active scenario and restore normal
  model parameters.
- POST /v1/restart — request an in-process TCP service restart.

Example start request:

    {
      "name": "sensor_offset",
      "duration_seconds": 30,
      "parameters": {"offset_c": 5}
    }

The service returns HTTP 202 when a scenario is accepted, 400 for invalid
configuration, 409 if another scenario is active, 401 for a missing/invalid
configured bearer token, and 413 for an oversized request body. Admin request
bodies are limited to 8192 bytes.

## Scenario matrix

| Scenario | Injected behavior | Expected driver-visible behavior | Failure class |
|---|---|---|---|
| normal | No injected fault | Normal thermal and protocol behavior | — |
| slow_heating | Reduces heating actuator rate (default factor 0.25) | Temperature rises more slowly | THERMAL_DEVIATION |
| slow_cooling | Reduces cooling actuator rate (default factor 0.25) | Temperature falls more slowly | THERMAL_DEVIATION |
| temperature_overshoot | Adds an unmodelled positive heat disturbance (default 3 °C/min) | Temperature can exceed setpoint | THERMAL_OVERSHOOT |
| setpoint_not_reached | Reduces heating and cooling actuator rates (default factor 0.02) | Setpoint is not reached during the scenario | SETPOINT_TIMEOUT |
| sensor_stuck_value | Freezes measured temperature at activation value or supplied value | Repeated identical temperature readings while internal model continues | SENSOR_FAULT |
| sensor_offset | Adds a configured sensor offset (default +5 °C) | Biased temperature reading | SENSOR_FAULT |
| sensor_disconnected | Rejects actual-temperature reads | Driver receives a protocol error | SENSOR_FAULT |
| stale_telemetry | Holds measured temperature at activation value or supplied value | Telemetry stops changing | SENSOR_FAULT |
| communication_timeout | Delays a response (default 2 s), then closes the session without a reply | Driver reaches its configured request timeout | COMMUNICATION_TIMEOUT |
| connection_loss | Closes S!MPAC client sessions | Driver observes disconnect and must reconnect | CONNECTION_LOSS |
| malformed_response | Sends an intentionally invalid response frame | Driver rejects the response | PROTOCOL_FAULT |
| unexpected_chamber_state | Forces output-1 readback to a configured boolean without changing internal run state | Driver sees an unexpected run/stop readback | STATE_MISMATCH |
| recovery_after_communication_loss | Drops connections during first half, restores service during second half | Client must reconnect after recovery | RECOVERY_TEST |
| recovery_after_sensor_fault | Disconnects sensor during first half, restores telemetry during second half | Sensor read fails then succeeds | RECOVERY_TEST |
| simulator_restart | Closes active S!MPAC clients, recreates the TCP listener and resets initial state | Existing client connection is lost; a new driver connection succeeds | SERVICE_RESTART |

## Watchdog and cleanup

All regular scenarios require an explicit duration from 0.1 through 3600 seconds.
The scenario engine records monotonic start/deadline values, emits a progress
heartbeat at least once per second while active, records diagnostic events and
failure classification, and automatically restores base model parameters at
the deadline. There are no retry loops. A scenario can be stopped early through
the admin API.

Recovery scenarios transition to a recovered phase halfway through their
duration and then remain healthy until the deadline. The current phase and
remaining duration are observable through GET /v1/scenario.

The simulator-restart operation is separately bounded: the TCP serving thread
must stop within three seconds, all tracked client sockets are closed, and the
listener is recreated on the same configured port. The admin service remains
available and increments restart_count. The operation resets in-memory chamber
state; it does not restart the Docker container or Python process.

## Scope and safety

All injected behavior is simulator-only. No fault injection is sent to a
physical chamber and no physical wiring or controller fault is claimed.
Scenario output indicators are software-generated. Do not use this API as a
physical HIL authorization mechanism.
