# Votschtechnik (Weiss Technik) climate chamber control from Python

This Python package allows to communicate with a Votschtechnik (or Weiss Technik?) climate chamber like this one 
![Picture of a climate chamber](https://www.weiss-technik.com/fileadmin/Redakteur/Weiss/Produkte/Images/Umweltsimulation/ClimeEvent2.png)
in an easy way using Python.

## Installation

Option 1 (install directly from GitHub):

```bash
python -m pip install git+https://github.com/ami3go/VotschTechnik-climate-chamber-Python.git
```

Option 2 (install a local checkout):

```bash
git clone https://github.com/ami3go/VotschTechnik-climate-chamber-Python.git
cd VotschTechnik-climate-chamber-Python
python -m pip install .
```

For development, install the checkout in editable mode:

```bash
python -m pip install -e .
```

### Uninstall

To uninstall this package just run

```bash
python -m pip uninstall VotschTechnikClimateChamber
```

## Usage

Just import and start using:

```Python
from VotschTechnikClimateChamber import ClimateChamber

chamber = ClimateChamber(
	ip = '130.60.165.218', # Use the IP address shown in the display of the climate chamber.
	temperature_min = -20, # Minimum limit, will rise an error if try to set temperature lower than this.
	temperature_max = 20, # Maximum limit, will rise an error if try to set temperature higher than this.
)
print(chamber.idn) # Prints 'Climate chamber vötschtechnik, LabEvent T/110/70/3, serial N° bla_bla_bla, manufactured in 2020'
chamber.temperature_set_point = 20 # °C.
print(f'The set temperature of the chamber is {chamber.temperature_set_point} °C.')
print(f'The actual temperature in the chamber is {chamber.temperature_measured} °C.')
```

### Typed numbered outputs and gradients

Digital outputs are addressed by the number reported by the chamber. Do not
assume a fixed count or that outputs 7/8 exist:

```Python
count = chamber.number_of_digital_outputs   # device-reported, validated 1..64
names = [chamber.digital_output_name(n) for n in range(1, count + 1)]
state = chamber.read_digital_output(2)      # bool; malformed replies raise
chamber.set_digital_output(2, True)         # caller must verify the readback
```

`read_digital_output` returns a strict `bool` and raises
`DigitalOutputReadbackError` for any other device reply. `DigitalOutputError`
covers invalid numbers/states and malformed count/name replies. These methods
perform one request each and do not cache device state.

The legacy `dryer` (output 8), `compressed_air` (output 7) and `is_running`
(output 1) properties delegate to the typed API. `gradient_up`/`gradient_down`
are programmable gradient mutation; their accepted ranges are exposed read-only
as `gradient_up_range`/`gradient_down_range` (`GRADIENT_*_LIMITS_C_PER_MIN`).
The units/ranges follow the S!MPAC simserv manual and still require site/HIL
verification. Setpoint ramp **readback** is a separate concern for the GUI.

## Reference

Check the source code, specifically in [this file](VotschTechnikClimateChamber/ClimateChamber.py). If there is a specific method in the `ClimateChamber` class to do what you want, use it. Otherwise you will have to send the commands using the method `ClimateChamber.query`. The available commands are those in the `COMMANDS_DICT` which is defined in [the same file](VotschTechnikClimateChamber/ClimateChamber.py). If your command is not in `COMMANDS_DICT` you will have to use the method `ClimateChamber.query_command_low_level` and enter the command numbers manually, as stated in the user manual, which is a pain.

## Discover compatible chambers (read-only)

The administrator can discover compatible Vötsch/Weiss S!MPAC/LabEvent controllers
on the **server's** local private IPv4 /24 networks, without issuing any
control commands:

```python
from VotschTechnikClimateChamber.discovery import discover_chambers

found = discover_chambers()                       # detected server-side private /24s
# or discover_chambers("192.168.10.0/24")         # explicit approved local subnet
# or discover_chambers("192.168.10.20")           # one chamber, longer timeout
for item in found:
    print(item.address, item.model, item.serial_number)
```

The scanner connects to TCP port **2049** with bounded timeouts and reads only
`GET CHAMBER INFO` (model and serial) via the normal driver. It never starts,
stops, modifies settings or authorizes operating a chamber. It is intentionally
limited to RFC1918 /24 or narrower networks (or a single /32 IP), at most 512 hosts, 16 concurrent
probes and a 12-second watchdog. A timeout may return a partial list; no result
does not prove a chamber absent. Run scans only on networks you manage and have
permission to query. GUI users must separately save the chosen chamber,
confirm a physical identity pin and comply with all HIL safety requirements.


## Standalone protocol simulator (software-only)

Run the deterministic S!MPAC TCP emulator without NiceGUI or physical hardware:

```bash
python -m VotschTechnikClimateChamber.simulator --host 127.0.0.1 --port 2049
```

The existing `ClimateChamber` API accepts an optional `port` argument; its
default remains 2049. The emulator identifies itself as
`SIMULATED LABEVENT SOFTWARE SIMULATOR`, serial
`SIM-SIMPAC-0001`. Its initial supported subset is limited to identity,
control-variable actual/setpoint, manual run state, numbered digital outputs
and gradient commands used by the current public driver API. Unsupported
commands are rejected. Output labels are software indicators, not physical
wiring descriptions. Temperature remains deterministic in this protocol-only
stage; thermal dynamics and fault scenarios are later stages.

This simulator is not a physical controller and must never be selected as an
automatic fallback for a failed physical chamber connection.


The exact implemented command/response subset and deliberately unsupported commands are documented in [the simulator protocol contract](docs/SIMPAC_SIMULATOR_PROTOCOL.md).

## Docker deployment (standalone simulator)

Requirements: Docker Engine and the Docker Compose v2 plugin.

Copy the example environment file and start the simulator:

```bash
cp .env.example .env
docker compose -f compose.yaml up --build -d
docker compose -f compose.yaml ps
docker compose -f compose.yaml logs -f
```

By default, the service is published on **127.0.0.1:2049** only. To make it
reachable from another machine on a trusted lab network, explicitly set
`SIMULATOR_BIND_ADDRESS=0.0.0.0` and use firewall rules to restrict access.
Do not expose the simulator to the public internet.

The container runs as UID/GID 10001, with a read-only root filesystem, a small
`/tmp` tmpfs, all Linux capabilities dropped, no-new-privileges enabled, no
Docker socket mount, and no privileged/host-network mode. It has memory, CPU
and process-count limits, restarts unless stopped, and receives SIGTERM with
a 10-second grace period.

### Environment configuration

| Variable | Default | Meaning |
|---|---:|---|
| `SIMULATOR_BIND_ADDRESS` | `127.0.0.1` | Host address for Docker port publishing |
| `SIMULATOR_PUBLISHED_PORT` | `2049` | Host-side published TCP port |
| `SIMULATOR_INITIAL_TEMPERATURE` | `25.0` | Initial measured temperature, °C |
| `SIMULATOR_INITIAL_SETPOINT` | `25.0` | Initial setpoint, °C |
| `SIMULATOR_MIN_TEMPERATURE` | `-40.0` | Accepted setpoint lower limit, °C |
| `SIMULATOR_MAX_TEMPERATURE` | `130.0` | Accepted setpoint upper limit, °C |
| `SIMULATOR_OUTPUT_COUNT` | `16` | Number of software output indicators (1..64) |
| `SIMULATOR_LOG_LEVEL` | `INFO` | DEBUG, INFO, WARNING, ERROR or CRITICAL |

The container listens internally on TCP/2049. The Python process also accepts
the existing `--host`, `--port` and initial-state command-line options.
Configuration is validated before the listener starts; invalid limits, port,
output count or log level cause a non-zero startup failure. There is no
persistent runtime state: restart resets the simulator to configured initial
values. Thermal model configuration is added with the thermal-model stage.

### Health semantics

Docker's process state indicates whether the process exists. The image
healthcheck additionally connects through the S!MPAC TCP endpoint using the
public `ClimateChamber` driver, verifies the explicit simulator model/serial
identity and reads temperature telemetry. A live process without a ready
protocol endpoint therefore does not become healthy. This is a software
readiness check, not physical hardware evidence.

Stop:

```bash
docker compose -f compose.yaml down
```

The simulator is software-only. No physical HIL is performed or implied.

The thermal model stage adds these validated parameters:

| Variable | Default | Meaning |
|---|---:|---|
| `SIMULATOR_AMBIENT_TEMPERATURE` | `22.0` | Ambient temperature, °C |
| `SIMULATOR_HEATING_RATE_C_PER_MIN` | `2.0` | Maximum heating actuator rate, °C/min |
| `SIMULATOR_COOLING_RATE_C_PER_MIN` | `1.5` | Maximum cooling actuator rate, °C/min |
| `SIMULATOR_THERMAL_TIME_CONSTANT_S` | `300.0` | First-order thermal time constant, seconds |
| `SIMULATOR_AMBIENT_COUPLING_PER_MIN_PER_C` | `0.02` | Ambient heat-exchange coefficient |
| `SIMULATOR_SETTLE_TOLERANCE_C` | `0.05` | Setpoint-reached deadband, °C |

See [the thermal model contract](docs/SIMULATOR_THERMAL_MODEL.md) for the
equation, operating-state definitions and software-only digital-output map.

## Simulator administration and fault scenarios

The simulator-control API is a separate HTTP service on port 8080. It is not
part of the S!MPAC protocol and no scenario/fault-injection command is sent to
the chamber driver. Docker publishes this API on **127.0.0.1:8080** by default;
do not change the publish address to a LAN interface unless a bearer token and
appropriate network restrictions are configured.

Endpoints:

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Admin service status, restart count and current scenario |
| GET | `/v1/scenarios` | Supported scenario names and failure classes |
| GET | `/v1/scenario` | Current scenario, phase, deadline, heartbeat and diagnostics |
| POST | `/v1/scenarios/start` | Start a bounded scenario |
| POST | `/v1/scenarios/stop` | Stop the active scenario and restore normal model settings |
| POST | `/v1/restart` | Request an in-process TCP service restart |

Example:

```bash
curl -s http://127.0.0.1:8080/v1/scenarios
curl -s -X POST http://127.0.0.1:8080/v1/scenarios/start \
  -H 'Content-Type: application/json' \
  -d '{"name":"sensor_offset","duration_seconds":30,"parameters":{"offset_c":5}}'
curl -s http://127.0.0.1:8080/v1/scenario
curl -s -X POST http://127.0.0.1:8080/v1/scenarios/stop \
  -H 'Content-Type: application/json' -d '{}'
```

Set `SIMULATOR_ADMIN_TOKEN` to require an Authorization header of
`Bearer <token>`. The token is optional because the Compose port is bound to
loopback by default. The restart API is controlled by
`SIMULATOR_ADMIN_ENABLE_RESTART`; it is enabled in the Compose example to
exercise restart recovery.

Admin configuration variables are `SIMULATOR_ADMIN_HOST` (default `127.0.0.1`
for direct execution), `SIMULATOR_ADMIN_PORT` (default `8080`),
`SIMULATOR_ADMIN_ENABLE_RESTART` and `SIMULATOR_ADMIN_TOKEN`. Compose binds the
admin listener inside the container and publishes it only on the host loopback
address by default. A simulator restart closes active S!MPAC client
sockets, recreates the TCP service and resets in-memory chamber state to the
configured initial conditions. The admin service remains available and
increments its restart counter.

Every scenario has a validated execution deadline (0.1–3600 seconds), a
progress heartbeat, bounded diagnostic history, failure classification and
automatic cleanup at expiry. Recovery scenarios deliberately fault the first
half of their duration and automatically restore service during the second
half. The complete scenario list and parameter schema are available from the
admin API.

The complete fault-scenario matrix, parameters, recovery phases and watchdog contract are documented in [the simulator scenario guide](docs/SIMULATOR_SCENARIOS.md).
