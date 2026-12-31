"""Public-driver integration tests against an automatically managed loopback server."""
import time
import unittest

from VotschTechnikClimateChamber import ClimateChamber
from VotschTechnikClimateChamber.simulator import SimulatorServer


class DriverSimulatorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.server = SimulatorServer("127.0.0.1", 0)
        self.server_thread = self.server.serve_in_thread()
        self.client = self.make_client()

    def make_client(self, timeout=0.25):
        return ClimateChamber(
            "127.0.0.1", -40, 130, timeout=timeout, port=self.server.address[1]
        )

    def tearDown(self):
        try:
            self.client.disconnect()
        except Exception:
            pass
        self.stop_server()

    def stop_server(self):
        if self.server is None:
            return
        try:
            self.server.shutdown()
        finally:
            self.server.close_clients()
            self.server.server_close()
            if self.server_thread is not None:
                self.server_thread.join(1.0)
        self.server = None

    def reconnect_client(self):
        try:
            self.client.disconnect()
        except Exception:
            pass
        self.client = self.make_client()

    def test_public_driver_full_supported_command_round_trip(self):
        self.assertIn("SIMULATED", self.client.test_system_type.upper())
        self.assertEqual(self.client.serial_number, "SIM-SIMPAC-0001")
        self.assertAlmostEqual(self.client.temperature_measured, 25.0, places=2)

        self.client.temperature_set_point = 31.5
        self.assertAlmostEqual(self.client.temperature_set_point, 31.5, places=2)
        self.client.gradient_up = 1.5
        self.client.gradient_down = 1.25
        self.assertAlmostEqual(self.client.gradient_up, 1.5, places=2)
        self.assertAlmostEqual(self.client.gradient_down, 1.25, places=2)

        self.assertEqual(self.client.number_of_digital_outputs, 16)
        self.assertIn("Dryer", self.client.digital_output_name(8))
        self.client.set_digital_output(8, True)
        self.assertIs(self.client.read_digital_output(8), True)
        self.client.set_digital_output(8, False)
        self.assertIs(self.client.read_digital_output(8), False)

        self.client.start()
        self.assertTrue(self.client.is_running)
        self.client.stop(verify_timeout=2)
        self.assertFalse(self.client.is_running)

    def test_sensor_fault_is_reported_and_clears(self):
        self.server.state.start_scenario("sensor_disconnected", 5)
        with self.assertRaises(Exception):
            self.client.temperature_measured
        self.server.state.stop_scenario()
        self.assertTrue(isinstance(self.client.temperature_measured, float))

    def test_communication_timeout_is_bounded_and_reconnects(self):
        self.server.state.start_scenario(
            "communication_timeout", 5, {"delay_seconds": 1.0}
        )
        started = time.monotonic()
        with self.assertRaises(Exception):
            self.client.temperature_measured
        self.assertLess(time.monotonic() - started, 0.8)
        self.server.state.stop_scenario()
        self.reconnect_client()
        self.assertTrue(isinstance(self.client.temperature_measured, float))

    def test_connection_loss_and_malformed_response_require_reconnect(self):
        self.server.state.start_scenario("connection_loss", 5)
        with self.assertRaises(Exception):
            self.client.temperature_measured
        self.server.state.stop_scenario()
        self.reconnect_client()
        self.assertTrue(isinstance(self.client.temperature_measured, float))

        self.server.state.start_scenario("malformed_response", 5)
        with self.assertRaises(Exception):
            self.client.temperature_measured
        self.server.state.stop_scenario()
        self.reconnect_client()
        self.assertTrue(isinstance(self.client.temperature_measured, float))

    def test_stale_telemetry_is_visible_through_public_driver(self):
        self.server.state.start_scenario("stale_telemetry", 5)
        frozen = self.client.temperature_measured
        self.client.start()
        time.sleep(0.1)
        self.assertAlmostEqual(self.client.temperature_measured, frozen, places=2)
        self.client.stop(verify_timeout=2)
        self.server.state.stop_scenario()

    def test_server_restart_closes_old_session_and_resets_state(self):
        faulthandler.dump_traceback_later(8, repeat=False)
        try:
            print("restart-test: starting chamber")
            self.client.start()
            port = self.server.server_address[1]
            print("restart-test: stopping old listener")
            self.stop_server()
            print("restart-test: old listener stopped")

            self.server = SimulatorServer("127.0.0.1", port)
            self.server_thread = self.server.serve_in_thread()
            print("restart-test: new listener started")
            with self.assertRaises(Exception):
                self.client.temperature_measured
            print("restart-test: old client rejected")
            self.reconnect_client()
            self.assertEqual(self.client.serial_number, "SIM-SIMPAC-0001")
            self.assertFalse(self.client.is_running)
            self.assertAlmostEqual(self.client.temperature_measured, 25.0, places=2)
        finally:
            faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    unittest.main()
