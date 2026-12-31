# Test layers

All automated tests are software-only and run without a physical chamber.

| Layer | Files | Scope |
|---|---|---|
| Unit | `test_transport.py`, `test_discovery.py`, `test_package.py`, `test_thermal_model.py`, `test_simulator_config.py` | Pure driver/model/configuration behavior and validation |
| Protocol | `test_simulator.py` | S!MPAC framing, malformed/oversized frames, multiple requests, identity, disconnect and reconnect |
| Scenario | `test_scenarios.py` | Fault injection, scenario deadlines, heartbeats, failure classification, recovery and admin API |
| Integration | `integration/test_driver_simulator.py` | Public `ClimateChamber` API against an automatically started loopback simulator, including timeouts, fault responses and reconnection |
| Docker integration | `.github/workflows/simulator-docker.yml` | Container build/readiness, public-driver thermal behavior, admin fault scenarios, recovery, in-process service restart and cleanup |

The offline and driver CI workflows run unittest discovery with a 90-second
watchdog. Docker integration uses explicit build, readiness, end-to-end and
cleanup deadlines, captures container logs on failure, and never accesses
physical hardware.
