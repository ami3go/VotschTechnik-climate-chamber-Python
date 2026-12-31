"""Standalone deterministic S!MPAC TCP protocol emulator.

Software simulator only; not a physical chamber or safety controller.
Only the command subset used by the current public driver is implemented.
"""
from __future__ import annotations

import argparse
import logging
import math
import socket
import socketserver
import threading
import time

SEPARATOR = b"\xb6"
TERMINATOR = b"\r"
MAX_REQUEST_BYTES = 4096
CLIENT_IDLE_TIMEOUT_SECONDS = 60.0
FRAME_TIMEOUT_SECONDS = 2.0
SIMULATOR_MODEL = "SIMULATED LABEVENT SOFTWARE SIMULATOR"
SIMULATOR_SERIAL = "SIM-SIMPAC-0001"
SIMULATOR_YEAR = "2099"


class SimulatorState:
    """Thread-safe chamber state backed by a deterministic thermal model."""

    def __init__(self, initial_temperature=25.0, initial_setpoint=25.0,
                 minimum_temperature=-40.0, maximum_temperature=130.0,
                 output_count=16, ambient_temperature=22.0,
                 heating_rate_c_per_min=2.0, cooling_rate_c_per_min=1.5,
                 thermal_time_constant_s=300.0,
                 ambient_coupling_per_min_per_c=0.02,
                 settle_tolerance_c=0.05):
        from .thermal_model import ThermalModel
        from .scenario import ScenarioEngine
        if type(output_count) is not int or not 1 <= output_count <= 64:
            raise ValueError("output_count must be an integer in 1..64")
        self.lock = threading.RLock()
        self.scenarios = ScenarioEngine()
        self.thermal = ThermalModel(
            temperature_c=initial_temperature, setpoint_c=initial_setpoint,
            ambient_temperature_c=ambient_temperature,
            minimum_temperature_c=minimum_temperature,
            maximum_temperature_c=maximum_temperature,
            heating_rate_c_per_min=heating_rate_c_per_min,
            cooling_rate_c_per_min=cooling_rate_c_per_min,
            thermal_time_constant_s=thermal_time_constant_s,
            ambient_coupling_per_min_per_c=ambient_coupling_per_min_per_c,
            settle_tolerance_c=settle_tolerance_c,
        )
        self.minimum_temperature = float(minimum_temperature)
        self.maximum_temperature = float(maximum_temperature)
        self.outputs = {n: False for n in range(1, output_count + 1)}
        self.output_count = output_count
        names = {
            1: "Simulator run state (software only)",
            2: "Simulated heating indicator (software only)",
            3: "Simulated cooling indicator (software only)",
            4: "Setpoint reached indicator (software only)",
            5: "Simulator fault indicator (software only)",
            6: "Sensor available indicator (software only)",
            7: "Compressed-air indicator (software only)",
            8: "Dryer indicator (software only)",
        }
        self.output_names = {
            n: names.get(n, "Simulated auxiliary output %d (software only)" % n)
            for n in self.outputs
        }
        self._base_heating_rate = self.thermal.heating_rate_c_per_min
        self._base_cooling_rate = self.thermal.cooling_rate_c_per_min
        self.gradient_up = 2.0
        self.gradient_down = 2.0
        self._has_started = False
        self._sync_outputs()

    @property
    def temperature(self):
        return self.thermal.temperature_c

    @property
    def setpoint(self):
        return self.thermal.setpoint_c

    @property
    def status(self):
        scenario = self.scenarios.snapshot()
        if scenario["active"] and (
                scenario["failure_class"] in (
                    "SENSOR_FAULT", "COMMUNICATION_TIMEOUT", "CONNECTION_LOSS",
                    "PROTOCOL_FAULT", "STATE_MISMATCH") or
                (scenario["scenario"] in ("recovery_after_communication_loss",
                                          "recovery_after_sensor_fault") and
                 scenario["phase"] == "active")):
            return "FAULTED"
        if not self.thermal.running:
            return "STOPPED" if self._has_started else "IDLE"
        if self.thermal.setpoint_reached:
            return "SETPOINT_REACHED"
        if abs(self.thermal.last_rate_c_per_min) <= 0.001:
            return "RUNNING"
        if self.thermal.temperature_c < self.thermal.setpoint_c:
            return "HEATING"
        if self.thermal.temperature_c > self.thermal.setpoint_c:
            return "COOLING"
        return "RUNNING"

    def _sync_outputs(self):
        if self.thermal.running:
            rate = self.thermal.last_rate_c_per_min
            if 2 in self.outputs:
                self.outputs[2] = rate > 0.001
            if 3 in self.outputs:
                self.outputs[3] = rate < -0.001
            if 4 in self.outputs:
                self.outputs[4] = self.thermal.setpoint_reached
        else:
            for number in (2, 3, 4):
                if number in self.outputs:
                    self.outputs[number] = False
        scenario = self.scenarios.snapshot()
        if 5 in self.outputs:
            self.outputs[5] = scenario["active"] and scenario["scenario"] != "normal"
        if 6 in self.outputs:
            self.outputs[6] = not self._sensor_disconnected(scenario)

    @staticmethod
    def _sensor_disconnected(scenario):
        return (
            scenario["active"] and (
                scenario["scenario"] == "sensor_disconnected" or
                (scenario["scenario"] == "recovery_after_sensor_fault"
                 and scenario["phase"] == "active")
            )
        )

    def _apply_scenario(self):
        scenario = self.scenarios.snapshot()
        self.thermal.heating_rate_c_per_min = self._base_heating_rate
        self.thermal.cooling_rate_c_per_min = self._base_cooling_rate
        self.thermal.disturbance_rate_c_per_min = 0.0
        if not scenario["active"]:
            return
        name = scenario["scenario"]
        params = scenario["parameters"]
        if name == "slow_heating":
            self.thermal.heating_rate_c_per_min *= params["factor"]
        elif name == "slow_cooling":
            self.thermal.cooling_rate_c_per_min *= params["factor"]
        elif name == "temperature_overshoot":
            self.thermal.disturbance_rate_c_per_min = params["bias_rate_c_per_min"]
        elif name == "setpoint_not_reached":
            self.thermal.heating_rate_c_per_min *= params["factor"]
            self.thermal.cooling_rate_c_per_min *= params["factor"]

    def start_scenario(self, name, duration_seconds, parameters=None):
        with self.lock:
            self.advance(0)
            params = {} if parameters is None else dict(parameters)
            if name in ("sensor_stuck_value", "stale_telemetry"):
                params.setdefault("value", self.temperature)
            result = self.scenarios.start(name, duration_seconds, params)
            self._apply_scenario()
            self._sync_outputs()
            return result

    def stop_scenario(self):
        with self.lock:
            result = self.scenarios.stop()
            self._apply_scenario()
            self._sync_outputs()
            return result

    def scenario_snapshot(self):
        with self.lock:
            self.advance(0)
            return self.scenarios.snapshot()

    @property
    def drop_connection(self):
        scenario = self.scenarios.snapshot()
        return scenario["active"] and (
            scenario["scenario"] == "connection_loss" or
            (scenario["scenario"] == "recovery_after_communication_loss"
             and scenario["phase"] == "active")
        )

    @property
    def malformed_response(self):
        scenario = self.scenarios.snapshot()
        return scenario["active"] and scenario["scenario"] == "malformed_response"

    @property
    def response_delay_seconds(self):
        scenario = self.scenarios.snapshot()
        if scenario["active"] and scenario["scenario"] == "communication_timeout":
            return scenario["parameters"]["delay_seconds"]
        return 0.0

    def _sensor_temperature(self):
        scenario = self.scenarios.snapshot()
        if self._sensor_disconnected(scenario):
            return None
        if scenario["active"] and scenario["scenario"] in (
                "sensor_stuck_value", "stale_telemetry"):
            return scenario["parameters"]["value"]
        if scenario["active"] and scenario["scenario"] == "sensor_offset":
            return self.temperature + scenario["parameters"]["offset_c"]
        return self.temperature

    def advance(self, elapsed_seconds=None):
        with self.lock:
            self.scenarios.tick()
            self._apply_scenario()
            self.thermal.advance(elapsed_seconds)
            self._sync_outputs()
            return self.thermal.last_rate_c_per_min

    def execute(self, command, args):
        with self.lock:
            self.advance()
            if command == "99997":
                self._require(args, 1)
                values = {"1": SIMULATOR_MODEL, "2": SIMULATOR_YEAR, "3": SIMULATOR_SERIAL}
                if args[0] not in values:
                    raise ValueError("unsupported chamber-info selector")
                return values[args[0]]
            if command in ("11004", "11002"):
                self._require(args, 1)
                self._control_variable(args[0])
                if command == "11004":
                    value = self._sensor_temperature()
                    if value is None:
                        raise ValueError("simulator injected sensor-disconnected fault")
                    return str(value)
                return str(self.setpoint)
            if command == "11001":
                self._require(args, 2)
                self._control_variable(args[0])
                value = self._number(args[1])
                if not self.minimum_temperature <= value <= self.maximum_temperature:
                    raise ValueError("setpoint outside simulator limits")
                self.thermal.setpoint_c = value
                return None
            if command == "14007":
                self._require(args, 0)
                return str(self.output_count)
            if command == "14010":
                self._require(args, 1)
                return self.output_names[self._output_number(args[0])]
            if command == "14003":
                self._require(args, 1)
                number = self._output_number(args[0])
                if number == 1:
                    scenario = self.scenarios.snapshot()
                    if scenario["active"] and scenario["scenario"] == "unexpected_chamber_state":
                        return "1" if scenario["parameters"]["forced_run_state"] else "0"
                return "1" if self.outputs[number] else "0"
            if command == "14001":
                self._require(args, 2)
                number = self._output_number(args[0])
                if args[1] not in ("0", "1"):
                    raise ValueError("digital output state must be 0 or 1")
                state = args[1] == "1"
                if 2 <= number <= 6:
                    raise ValueError("outputs 2..6 are model-managed indicators")
                self.outputs[number] = state
                if number == 1:
                    self.thermal.running = state
                    if state:
                        self._has_started = True
                        # Do not carry passive ambient drift into the active mode.
                        self.thermal.last_rate_c_per_min = 0.0
                    self._sync_outputs()
                return None
            if command in ("11066", "11070"):
                self._require(args, 1)
                self._control_variable(args[0])
                return str(self.gradient_up if command == "11066" else self.gradient_down)
            if command in ("11068", "11072"):
                self._require(args, 2)
                self._control_variable(args[0])
                value = self._number(args[1])
                if command == "11068":
                    self.gradient_up = value
                else:
                    self.gradient_down = value
                return None
            raise NotImplementedError("unsupported S!MPAC command %s" % command)

    @staticmethod
    def _require(args, count):
        if len(args) != count:
            raise ValueError("expected %d arguments, got %d" % (count, len(args)))

    @staticmethod
    def _number(value):
        try:
            number = float(value)
        except (ValueError, TypeError, OverflowError):
            raise ValueError("expected numeric argument")
        if not math.isfinite(number):
            raise ValueError("numeric argument must be finite")
        return number

    @staticmethod
    def _control_variable(value):
        if value != "1":
            raise ValueError("only control variable 1 is supported")

    def _output_number(self, value):
        try:
            number = int(value)
        except (ValueError, TypeError):
            raise ValueError("invalid output number")
        if str(number) != value or number not in self.outputs:
            raise ValueError("digital output unavailable")
        return number


class _Handler(socketserver.StreamRequestHandler):
    def setup(self):
        super().setup()
        self.request.settimeout(CLIENT_IDLE_TIMEOUT_SECONDS)
        self.server.register_connection(self.request)

    def finish(self):
        self.server.unregister_connection(self.request)
        super().finish()

    def handle(self):
        # Idle time between commands is separate from the bounded frame deadline.
        while True:
            frame = bytearray()
            try:
                self.request.settimeout(CLIENT_IDLE_TIMEOUT_SECONDS)
                first = self.request.recv(1)
                if not first:
                    return
                frame.extend(first)
                self.request.settimeout(FRAME_TIMEOUT_SECONDS)
                while len(frame) <= MAX_REQUEST_BYTES and not frame.endswith(TERMINATOR):
                    chunk = self.request.recv(1)
                    if not chunk:
                        return
                    frame.extend(chunk)
            except (OSError, TimeoutError):
                return
            if len(frame) > MAX_REQUEST_BYTES:
                self._error("request exceeds maximum size")
                return
            if not frame.endswith(TERMINATOR):
                self._error("incomplete frame; CR required")
                return
            payload = bytes(frame[:-1])
            if not payload:
                self._error("empty request")
                continue
            try:
                fields = payload.split(SEPARATOR)
                if len(fields) < 2 or len(fields) > 6:
                    raise ValueError("invalid field count")
                command_raw, chamber_raw = fields[:2]
                if len(command_raw) != 5 or not command_raw.isdigit():
                    raise ValueError("command identifier must be five digits")
                if chamber_raw != b"1":
                    raise ValueError("only chamber index 1 is supported")
                command = command_raw.decode("ascii")
                args = [field.decode("ascii") for field in fields[2:]]
                state = self.server.state
                state.advance()
                if state.drop_connection:
                    logging.getLogger(__name__).warning("scenario_connection_dropped")
                    return
                delay = state.response_delay_seconds
                if delay:
                    time.sleep(delay)
                    # Intentionally close without a reply so the client sees a bounded timeout.
                    return
                if state.malformed_response:
                    self.request.sendall(b"SIMULATOR_INJECTED_MALFORMED_RESPONSE\r")
                    return
                result = state.execute(command, args)
                response = b"1"
                if result is not None:
                    response += SEPARATOR + str(result).encode("ascii")
                self.request.sendall(response + TERMINATOR)
            except OSError:
                return
            except (UnicodeDecodeError, ValueError, NotImplementedError, KeyError) as exc:
                self._error(str(exc))

    def _error(self, message):
        logging.getLogger(__name__).warning("simulator_request_rejected reason=%s", message)
        response = b"0" + SEPARATOR + message.encode("ascii", "replace")[:200] + TERMINATOR
        try:
            self.wfile.write(response)
            self.wfile.flush()
        except OSError:
            return


class SimulatorServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host="127.0.0.1", port=2049, **state_options):
        self.state = SimulatorState(**state_options)
        self._connections = set()
        self._connections_lock = threading.RLock()
        super().__init__((host, port), _Handler)

    @property
    def address(self):
        """Bound listener address, retained for simulator API compatibility."""
        return self.server_address[0], self.server_address[1]

    def serve_in_thread(self):
        thread = threading.Thread(
            target=self.serve_forever, name="simpac-simulator", daemon=True
        )
        thread.start()
        return thread

    def close(self):
        self.shutdown()
        self.close_clients()
        self.server_close()

    def register_connection(self, connection):
        with self._connections_lock:
            self._connections.add(connection)

    def unregister_connection(self, connection):
        with self._connections_lock:
            self._connections.discard(connection)

    def close_clients(self):
        with self._connections_lock:
            connections = list(self._connections)
            self._connections.clear()
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                connection.close()
            except OSError:
                pass


def main():
    import argparse
    import signal
    from .simulator_admin import SimulatorAdminServer
    from .simulator_config import SimulatorConfig

    config = SimulatorConfig.from_env()
    parser = argparse.ArgumentParser(description="Explicit S!MPAC software simulator")
    parser.add_argument("--host", default=config.host)
    parser.add_argument("--port", type=int, default=config.port)
    parser.add_argument("--initial-temperature", type=float, default=config.initial_temperature)
    parser.add_argument("--initial-setpoint", type=float, default=config.initial_setpoint)
    parser.add_argument("--minimum-temperature", type=float, default=config.minimum_temperature)
    parser.add_argument("--maximum-temperature", type=float, default=config.maximum_temperature)
    parser.add_argument("--output-count", type=int, default=config.output_count)
    parser.add_argument("--ambient-temperature", type=float, default=config.ambient_temperature)
    parser.add_argument("--heating-rate", type=float, default=config.heating_rate_c_per_min)
    parser.add_argument("--cooling-rate", type=float, default=config.cooling_rate_c_per_min)
    parser.add_argument("--thermal-time-constant", type=float, default=config.thermal_time_constant_s)
    parser.add_argument("--ambient-coupling", type=float, default=config.ambient_coupling_per_min_per_c)
    parser.add_argument("--settle-tolerance", type=float, default=config.settle_tolerance_c)
    parser.add_argument("--log-level", default=config.log_level)
    args = parser.parse_args()
    config = SimulatorConfig(
        host=args.host, port=args.port,
        initial_temperature=args.initial_temperature, initial_setpoint=args.initial_setpoint,
        minimum_temperature=args.minimum_temperature, maximum_temperature=args.maximum_temperature,
        output_count=args.output_count, ambient_temperature=args.ambient_temperature,
        heating_rate_c_per_min=args.heating_rate, cooling_rate_c_per_min=args.cooling_rate,
        thermal_time_constant_s=args.thermal_time_constant,
        ambient_coupling_per_min_per_c=args.ambient_coupling,
        settle_tolerance_c=args.settle_tolerance,
        admin_host=config.admin_host, admin_port=config.admin_port,
        admin_enable_restart=config.admin_enable_restart, admin_token=config.admin_token,
        log_level=args.log_level,
    )
    logging.basicConfig(
        level=getattr(logging, config.log_level.upper()),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    def create_tcp_server():
        return SimulatorServer(
            config.host, config.port,
            initial_temperature=config.initial_temperature,
            initial_setpoint=config.initial_setpoint,
            minimum_temperature=config.minimum_temperature,
            maximum_temperature=config.maximum_temperature,
            output_count=config.output_count,
            ambient_temperature=config.ambient_temperature,
            heating_rate_c_per_min=config.heating_rate_c_per_min,
            cooling_rate_c_per_min=config.cooling_rate_c_per_min,
            thermal_time_constant_s=config.thermal_time_constant_s,
            ambient_coupling_per_min_per_c=config.ambient_coupling_per_min_per_c,
            settle_tolerance_c=config.settle_tolerance_c,
        )

    stop_event = threading.Event()
    tcp_server = create_tcp_server()
    admin_server = SimulatorAdminServer(
        config.admin_host, config.admin_port, tcp_server.state,
        enable_restart=config.admin_enable_restart,
        admin_token=config.admin_token,
    )

    def start_tcp_thread(server):
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.2},
            name="simpac-server", daemon=False,
        )
        thread.start()
        return thread

    tcp_thread = start_tcp_thread(tcp_server)
    admin_thread = threading.Thread(
        target=admin_server.serve_forever, kwargs={"poll_interval": 0.2},
        name="simulator-admin", daemon=False,
    )
    admin_thread.start()

    def request_shutdown(signum, _frame):
        logging.info("simulator_shutdown_requested signal=%s", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)
    logging.info(
        "simulator_ready host=%s port=%d admin_host=%s admin_port=%d identity=%s serial=%s",
        *tcp_server.server_address, *admin_server.server_address,
        SIMULATOR_MODEL, SIMULATOR_SERIAL,
    )
    try:
        while not stop_event.wait(0.5):
            tcp_server.state.advance(0.5)
            if admin_server.restart_event.is_set():
                admin_server.restart_event.clear()
                logging.warning("simulator_restart_started restart_count=%d",
                                admin_server.restart_count + 1)
                try:
                    tcp_server.shutdown()
                    tcp_server.close_clients()
                    deadline = admin_server.restart_deadline
                    while tcp_thread.is_alive() and time.monotonic() < deadline:
                        tcp_thread.join(timeout=0.5)
                        admin_server.restart_heartbeat()
                    if tcp_thread.is_alive():
                        raise RuntimeError("TCP server did not stop within restart deadline")
                    tcp_server.server_close()
                    tcp_server = create_tcp_server()
                    admin_server.state = tcp_server.state
                    tcp_thread = start_tcp_thread(tcp_server)
                    admin_server.complete_restart()
                except Exception as exc:
                    admin_server.fail_restart(str(exc))
                    raise
    finally:
        stop_event.set()
        tcp_server.shutdown()
        tcp_server.close_clients()
        tcp_server.server_close()
        admin_server.shutdown()
        admin_server.server_close()
        tcp_thread.join(timeout=3.0)
        admin_thread.join(timeout=3.0)
        if tcp_thread.is_alive() or admin_thread.is_alive():
            logging.error("simulator_shutdown_timeout tcp_alive=%s admin_alive=%s",
                          tcp_thread.is_alive(), admin_thread.is_alive())
            raise SystemExit(1)


if __name__ == "__main__":
    main()
