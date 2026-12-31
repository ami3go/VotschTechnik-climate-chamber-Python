"""Fault scenario engine, simulator injection and admin API tests."""
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from VotschTechnikClimateChamber.scenario import ScenarioEngine
from VotschTechnikClimateChamber.simulator import SimulatorState
from VotschTechnikClimateChamber.simulator_admin import SimulatorAdminServer


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class ScenarioEngineTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.engine = ScenarioEngine(clock=self.clock)

    def test_deadline_heartbeat_and_bounded_completion(self):
        started = self.engine.start("slow_heating", 3.0, {"factor": 0.2})
        self.assertTrue(started["active"])
        self.assertEqual(started["failure_class"], "THERMAL_DEVIATION")
        self.assertEqual(started["deadline_monotonic"], 103.0)
        self.clock.now += 1.1
        heartbeat = self.engine.tick()
        self.assertTrue(any(x["event"] == "scenario_heartbeat" for x in heartbeat["diagnostics"]))
        self.clock.now += 2.0
        completed = self.engine.tick()
        self.assertFalse(completed["active"])
        self.assertEqual(completed["phase"], "completed")
        self.assertEqual(completed["last_result"], "completed")

    def test_recovery_scenarios_have_bounded_recovery_phase(self):
        for name in ("recovery_after_communication_loss", "recovery_after_sensor_fault"):
            with self.subTest(name=name):
                engine = ScenarioEngine(clock=self.clock)
                engine.start(name, 10.0)
                self.assertEqual(engine.snapshot()["phase"], "active")
                self.clock.now += 5.1
                self.assertEqual(engine.tick()["phase"], "recovered")
                self.clock.now += 5.0
                self.assertFalse(engine.tick()["active"])
                self.clock.now += 1.0

    def test_invalid_scenario_parameters_and_deadlines_are_rejected(self):
        invalid = (
            ("unknown", 1, {}),
            ("slow_heating", 0, {}),
            ("slow_heating", 3601, {}),
            ("slow_heating", 5, {"factor": 2}),
            ("sensor_offset", 5, {"offset_c": float("nan")}),
            ("communication_timeout", 5, {"delay_seconds": 100}),
            ("normal", 5, {"unrecognized": True}),
        )
        for name, duration, parameters in invalid:
            with self.subTest(name=name, duration=duration, parameters=parameters):
                with self.assertRaises(ValueError):
                    self.engine.start(name, duration, parameters)

    def test_only_one_scenario_can_run_and_stop_cleans_up(self):
        self.engine.start("sensor_offset", 10, {"offset_c": 4})
        with self.assertRaises(RuntimeError):
            self.engine.start("slow_heating", 10)
        stopped = self.engine.stop()
        self.assertFalse(stopped["active"])
        self.assertEqual(stopped["phase"], "cancelled")


class SimulatorScenarioTests(unittest.TestCase):
    def make_state(self):
        state = SimulatorState(initial_temperature=25, initial_setpoint=35)
        clock = FakeClock()
        state.scenarios = ScenarioEngine(clock=clock)
        return state, clock

    def test_slow_heating_and_cooling_restore_base_rates(self):
        state, clock = self.make_state()
        base_heat = state.thermal.heating_rate_c_per_min
        base_cool = state.thermal.cooling_rate_c_per_min
        state.start_scenario("slow_heating", 10, {"factor": 0.1})
        self.assertAlmostEqual(state.thermal.heating_rate_c_per_min, base_heat * 0.1)
        state.stop_scenario()
        self.assertEqual(state.thermal.heating_rate_c_per_min, base_heat)
        state.start_scenario("slow_cooling", 10, {"factor": 0.2})
        self.assertAlmostEqual(state.thermal.cooling_rate_c_per_min, base_cool * 0.2)
        clock.now += 11
        state.advance(0)
        self.assertEqual(state.thermal.cooling_rate_c_per_min, base_cool)

    def test_overshoot_and_setpoint_not_reached_overrides(self):
        state, _ = self.make_state()
        state.thermal.setpoint_c = 25.0
        state.thermal.running = True
        state.start_scenario("temperature_overshoot", 10, {"bias_rate_c_per_min": 4})
        self.assertEqual(state.thermal.disturbance_rate_c_per_min, 4)
        state.advance(60)
        self.assertGreater(state.temperature, 25.0)
        state.stop_scenario()
        state.thermal.setpoint_c = 35.0
        state.start_scenario("setpoint_not_reached", 10, {"factor": 0.01})
        self.assertLess(state.thermal.heating_rate_c_per_min, 0.1)
        state.advance(60)
        self.assertFalse(state.thermal.setpoint_reached)

    def test_sensor_stuck_offset_disconnected_and_stale(self):
        state, _ = self.make_state()
        state.start_scenario("sensor_stuck_value", 10)
        stuck = state._sensor_temperature()
        state.thermal.running = True
        state.advance(60)
        self.assertEqual(state._sensor_temperature(), stuck)
        state.stop_scenario()

        state.start_scenario("sensor_offset", 10, {"offset_c": 7})
        self.assertAlmostEqual(state._sensor_temperature(), state.temperature + 7)
        state.stop_scenario()

        state.start_scenario("sensor_disconnected", 10)
        self.assertIsNone(state._sensor_temperature())
        with self.assertRaises(ValueError):
            state.execute("11004", ["1"])
        self.assertFalse(state.outputs[6])
        state.stop_scenario()

        state.start_scenario("stale_telemetry", 10)
        stale = state._sensor_temperature()
        state.advance(60)
        self.assertEqual(state._sensor_temperature(), stale)

    def test_communication_protocol_and_unexpected_state_faults(self):
        state, _ = self.make_state()
        state.start_scenario("communication_timeout", 10, {"delay_seconds": 2})
        self.assertEqual(state.response_delay_seconds, 2)
        state.stop_scenario()

        state.start_scenario("connection_loss", 10)
        self.assertTrue(state.drop_connection)
        state.stop_scenario()

        state.start_scenario("malformed_response", 10)
        self.assertTrue(state.malformed_response)
        state.stop_scenario()

        state.execute("14001", ["1", "1"])
        state.start_scenario("unexpected_chamber_state", 10, {"forced_run_state": False})
        self.assertEqual(state.execute("14003", ["1"]), "0")
        self.assertTrue(state.outputs[1])

    def test_recovery_scenarios_clear_faults_automatically(self):
        state, clock = self.make_state()
        state.start_scenario("recovery_after_communication_loss", 10)
        self.assertTrue(state.drop_connection)
        clock.now += 5.1
        state.advance(0)
        self.assertFalse(state.drop_connection)
        self.assertEqual(state.scenario_snapshot()["phase"], "recovered")

        state.stop_scenario()
        state.start_scenario("recovery_after_sensor_fault", 10)
        self.assertIsNone(state._sensor_temperature())
        clock.now += 5.1
        state.advance(0)
        self.assertIsNotNone(state._sensor_temperature())

    def test_normal_scenario_does_not_inject_a_fault(self):
        state, _ = self.make_state()
        state.start_scenario("normal", 10)
        self.assertFalse(state.drop_connection)
        self.assertFalse(state.malformed_response)
        self.assertEqual(state.response_delay_seconds, 0)
        self.assertFalse(state.outputs[5])


class SimulatorAdminTests(unittest.TestCase):
    def setUp(self):
        self.state = SimulatorState()
        self.server = SimulatorAdminServer(
            "127.0.0.1", 0, self.state, enable_restart=True, admin_token="test-token"
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.headers = {"Authorization": "Bearer test-token"}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(1.0)

    def request(self, path, method="GET", payload=None, auth=True):
        headers = dict(self.headers) if auth else {}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(self.base + path, data=data, headers=headers, method=method)
        with urlopen(request, timeout=2) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_admin_lists_and_starts_stops_scenarios(self):
        status, listing = self.request("/v1/scenarios")
        self.assertEqual(status, 200)
        names = {item["name"] for item in listing["scenarios"]}
        self.assertIn("sensor_disconnected", names)
        self.assertIn("simulator_restart", names)

        status, started = self.request(
            "/v1/scenarios/start", "POST",
            {"name": "sensor_offset", "duration_seconds": 10, "parameters": {"offset_c": 3}},
        )
        self.assertEqual(status, 202)
        self.assertTrue(started["active"])
        status, stopped = self.request("/v1/scenarios/stop", "POST", {})
        self.assertEqual(status, 200)
        self.assertFalse(stopped["active"])

    def test_admin_restart_is_separate_and_authorized(self):
        status, response = self.request("/v1/scenarios/start", "POST",
                                        {"name": "simulator_restart"})
        self.assertEqual(status, 202)
        self.assertEqual(response["status"], "restart_requested")
        self.assertTrue(self.server.restart_event.is_set())
        self.assertEqual(self.server.restart_phase, "requested")
        self.assertTrue(self.server.restart_in_progress)
        self.assertEqual(self.server.restart_status()["failure_class"], "SERVICE_RESTART")

    def test_restart_endpoint_accepts_empty_json_body(self):
        status, response = self.request("/v1/restart", "POST")
        self.assertEqual(status, 202)
        self.assertEqual(response["status"], "restart_requested")

    def test_admin_requires_bearer_token_when_configured(self):
        with self.assertRaises(HTTPError) as raised:
            self.request("/health", auth=False)
        self.assertEqual(raised.exception.code, 401)


if __name__ == "__main__":
    unittest.main()
