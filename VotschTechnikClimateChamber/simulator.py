"""Standalone deterministic S!MPAC TCP protocol emulator.

Software simulator only; not a physical chamber or safety controller.
Only the command subset used by the current public driver is implemented.
"""
from __future__ import annotations

import argparse
import logging
import math
import socketserver
import threading

SEPARATOR = b"\xb6"
TERMINATOR = b"\r"
MAX_REQUEST_BYTES = 4096
SIMULATOR_MODEL = "SIMULATED LABEVENT SOFTWARE SIMULATOR"
SIMULATOR_SERIAL = "SIM-SIMPAC-0001"
SIMULATOR_YEAR = "2099"


class SimulatorState:
    def __init__(self, initial_temperature=25.0, initial_setpoint=25.0,
                 minimum_temperature=-40.0, maximum_temperature=130.0,
                 output_count=16):
        vals = (initial_temperature, initial_setpoint, minimum_temperature, maximum_temperature)
        if not all(math.isfinite(float(v)) for v in vals):
            raise ValueError("temperature values must be finite")
        if not minimum_temperature < maximum_temperature:
            raise ValueError("minimum_temperature must be below maximum_temperature")
        if not minimum_temperature <= initial_temperature <= maximum_temperature:
            raise ValueError("initial_temperature outside limits")
        if not minimum_temperature <= initial_setpoint <= maximum_temperature:
            raise ValueError("initial_setpoint outside limits")
        if type(output_count) is not int or not 1 <= output_count <= 64:
            raise ValueError("output_count must be an integer in 1..64")
        self.lock = threading.RLock()
        self.temperature = float(initial_temperature)
        self.setpoint = float(initial_setpoint)
        self.minimum_temperature = float(minimum_temperature)
        self.maximum_temperature = float(maximum_temperature)
        self.outputs = {n: False for n in range(1, output_count + 1)}
        self.output_count = output_count
        self.output_names = {n: "Simulated digital output %d" % n for n in self.outputs}
        if output_count >= 1:
            self.output_names[1] = "Simulator run state (software only)"
        if output_count >= 7:
            self.output_names[7] = "Simulator compressed-air indicator (software only)"
        if output_count >= 8:
            self.output_names[8] = "Simulator dryer indicator (software only)"
        self.gradient_up = 2.0
        self.gradient_down = 2.0

    def execute(self, command, args):
        with self.lock:
            if command == "99997":
                self._require(args, 1)
                values = {"1": SIMULATOR_MODEL, "2": SIMULATOR_YEAR, "3": SIMULATOR_SERIAL}
                if args[0] not in values:
                    raise ValueError("unsupported chamber-info selector")
                return values[args[0]]
            if command in ("11004", "11002"):
                self._require(args, 1)
                self._control_variable(args[0])
                return str(self.temperature if command == "11004" else self.setpoint)
            if command == "11001":
                self._require(args, 2)
                self._control_variable(args[0])
                value = self._number(args[1])
                if not self.minimum_temperature <= value <= self.maximum_temperature:
                    raise ValueError("setpoint outside simulator limits")
                self.setpoint = value
                return None
            if command == "14007":
                self._require(args, 0)
                return str(self.output_count)
            if command == "14010":
                self._require(args, 1)
                return self.output_names[self._output_number(args[0])]
            if command == "14003":
                self._require(args, 1)
                return "1" if self.outputs[self._output_number(args[0])] else "0"
            if command == "14001":
                self._require(args, 2)
                number = self._output_number(args[0])
                if args[1] not in ("0", "1"):
                    raise ValueError("digital output state must be 0 or 1")
                self.outputs[number] = args[1] == "1"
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
        self.request.settimeout(2.0)

    def handle(self):
        # The S!MPAC terminator is CR, not LF. socket.makefile().readline()
        # waits for LF by default and would deadlock against a CR-only client.
        while True:
            frame = bytearray()
            try:
                while len(frame) <= MAX_REQUEST_BYTES:
                    chunk = self.request.recv(1)
                    if not chunk:
                        return
                    frame.extend(chunk)
                    if chunk == TERMINATOR:
                        break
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
                result = self.server.state.execute(command, args)
                response = b"1"
                if result is not None:
                    response += SEPARATOR + str(result).encode("ascii")
                self.request.sendall(response + TERMINATOR)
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
        super().__init__((host, port), _Handler)


def main():
    import argparse
    import signal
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
    parser.add_argument("--log-level", default=config.log_level)
    args = parser.parse_args()
    config = SimulatorConfig(
        host=args.host, port=args.port,
        initial_temperature=args.initial_temperature, initial_setpoint=args.initial_setpoint,
        minimum_temperature=args.minimum_temperature, maximum_temperature=args.maximum_temperature,
        output_count=args.output_count, log_level=args.log_level,
    )
    logging.basicConfig(
        level=getattr(logging, config.log_level.upper()),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    server = SimulatorServer(
        config.host, config.port,
        initial_temperature=config.initial_temperature,
        initial_setpoint=config.initial_setpoint,
        minimum_temperature=config.minimum_temperature,
        maximum_temperature=config.maximum_temperature,
        output_count=config.output_count,
    )
    serving = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.2},
        name="simpac-server", daemon=False,
    )
    def request_shutdown(signum, _frame):
        logging.info("simulator_shutdown_requested signal=%s", signum)
        threading.Thread(target=server.shutdown, name="simpac-shutdown", daemon=True).start()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)
    logging.info("simulator_ready host=%s port=%d identity=%s serial=%s",
                 *server.server_address, SIMULATOR_MODEL, SIMULATOR_SERIAL)
    serving.start()
    try:
        serving.join()
    finally:
        server.shutdown()
        server.server_close()
        serving.join(timeout=3.0)
        if serving.is_alive():
            logging.error("simulator_shutdown_timeout seconds=3")
            raise SystemExit(1)


if __name__ == "__main__":
    main()
