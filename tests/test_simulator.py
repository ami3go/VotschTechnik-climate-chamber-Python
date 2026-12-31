"""Loopback tests against the public driver; no physical chamber access."""
import socket
import threading
import time
import unittest

from VotschTechnikClimateChamber import ClimateChamber
from VotschTechnikClimateChamber.simulator import SimulatorServer


class SimulatorDriverTests(unittest.TestCase):
    def setUp(self):
        self.server = SimulatorServer("127.0.0.1", 0)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()
        self.client = ClimateChamber(
            "127.0.0.1", -40, 130, timeout=0.5,
            port=self.server.server_address[1]
        )

    def tearDown(self):
        self.client.disconnect()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(1.0)

    def test_explicit_identity(self):
        self.assertIn("SIMULATED", self.client.test_system_type)
        self.assertEqual(self.client.serial_number, "SIM-SIMPAC-0001")

    def test_temperature_and_setpoint(self):
        self.assertEqual(self.client.temperature_measured, 25.0)
        self.client.temperature_set_point = 31.5
        self.assertEqual(self.client.temperature_set_point, 31.5)

    def test_start_stop_and_readback(self):
        self.assertFalse(self.client.is_running)
        self.client.start()
        self.assertTrue(self.client.is_running)
        self.client.stop(verify_timeout=0.5)
        self.assertFalse(self.client.is_running)

    def test_digital_outputs(self):
        self.assertEqual(self.client.number_of_digital_outputs, 16)
        self.assertIn("software only", self.client.digital_output_name(8))
        self.client.set_digital_output(8, True)
        self.assertTrue(self.client.read_digital_output(8))

    def test_gradients(self):
        self.assertEqual(self.client.gradient_up, 2.0)
        self.assertEqual(self.client.gradient_down, 2.0)
        self.client.gradient_up = 1.5
        self.client.gradient_down = 1.25
        self.assertEqual(self.client.gradient_up, 1.5)
        self.assertEqual(self.client.gradient_down, 1.25)

    def test_connection_survives_normal_idle_interval(self):
        self.assertAlmostEqual(self.client.temperature_measured, 25.0, places=2)
        time.sleep(2.2)
        self.assertAlmostEqual(self.client.temperature_measured, 25.0, places=2)

    def test_reconnect(self):
        self.assertEqual(self.client.temperature_measured, 25.0)
        self.client.disconnect()
        self.client = ClimateChamber(
            "127.0.0.1", -40, 130, timeout=0.5,
            port=self.server.server_address[1]
        )
        self.assertEqual(self.client.temperature_set_point, 25.0)

    def test_malformed_and_unsupported_requests(self):
        with socket.create_connection(self.server.server_address, timeout=1) as sock:
            sock.sendall(b"bad\r")
            self.assertTrue(sock.recv(256).startswith(b"0\xb6"))
            sock.sendall(b"99999\xb61\r")
            self.assertTrue(sock.recv(256).startswith(b"0\xb6"))


    def test_partial_frame_and_multiple_requests_on_one_connection(self):
        with socket.create_connection(self.server.server_address, timeout=1) as sock:
            sock.sendall(b"99997\xb6")
            sock.sendall(b"1\xb61\r")
            self.assertEqual(sock.recv(256), b"1\xb6SIMULATED LABEVENT SOFTWARE SIMULATOR\r")
            sock.sendall(b"11004\xb61\xb61\r")
            response = sock.recv(256)
            fields = response.rstrip(b"\r").split(b"\xb6")
            self.assertEqual(fields[0], b"1")
            self.assertAlmostEqual(float(fields[1]), 25.0, places=2)

    def test_empty_and_oversized_requests(self):
        with socket.create_connection(self.server.server_address, timeout=1) as sock:
            sock.sendall(b"\r")
            self.assertTrue(sock.recv(256).startswith(b"0\xb6"))
        with socket.create_connection(self.server.server_address, timeout=1) as sock:
            sock.sendall(b"x" * 4097)
            self.assertTrue(sock.recv(256).startswith(b"0\xb6"))


if __name__ == "__main__":
    unittest.main()
