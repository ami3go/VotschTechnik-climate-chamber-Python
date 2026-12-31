"""Container readiness probe through the public driver API."""
from __future__ import annotations

import argparse
import sys

from .ClimateChamber import ClimateChamber


def check(host: str, port: int, timeout: float = 1.0) -> bool:
    client = None
    try:
        client = ClimateChamber(host, -1000.0, 1000.0, timeout=timeout, port=port)
        if "SIMULATED" not in client.test_system_type.upper():
            return False
        if not client.serial_number.startswith("SIM-"):
            return False
        temperature = client.temperature_measured
        return temperature == temperature and abs(temperature) < 1e6
    except Exception:
        return False
    finally:
        if client is not None:
            try:
                client.disconnect()
            except Exception:
                pass


def main():
    parser = argparse.ArgumentParser(description="Check simulator protocol readiness")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=2049)
    parser.add_argument("--timeout", type=float, default=1.0)
    args = parser.parse_args()
    if not 0 < args.timeout <= 5 or not 1 <= args.port <= 65535:
        print("invalid health-check arguments", file=sys.stderr)
        raise SystemExit(2)
    if not check(args.host, args.port, args.timeout):
        print("simulator protocol is not ready", file=sys.stderr)
        raise SystemExit(1)
    print("simulator protocol ready")


if __name__ == "__main__":
    main()
