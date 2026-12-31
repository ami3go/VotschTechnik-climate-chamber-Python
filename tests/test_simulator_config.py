"""Environment configuration validation; no network or hardware access."""
import unittest

from VotschTechnikClimateChamber.simulator_config import SimulatorConfig


class SimulatorConfigTests(unittest.TestCase):
    def test_defaults_are_loopback_safe(self):
        config = SimulatorConfig.from_env({})
        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 2049)
        self.assertEqual(config.output_count, 16)

    def test_environment_values(self):
        config = SimulatorConfig.from_env({
            "SIMULATOR_HOST": "0.0.0.0",
            "SIMULATOR_PORT": "2050",
            "SIMULATOR_INITIAL_TEMPERATURE": "18.5",
            "SIMULATOR_INITIAL_SETPOINT": "22",
            "SIMULATOR_MIN_TEMPERATURE": "-30",
            "SIMULATOR_MAX_TEMPERATURE": "90",
            "SIMULATOR_OUTPUT_COUNT": "8",
            "SIMULATOR_LOG_LEVEL": "debug",
        })
        self.assertEqual(config.host, "0.0.0.0")
        self.assertEqual(config.port, 2050)
        self.assertEqual(config.initial_temperature, 18.5)
        self.assertEqual(config.output_count, 8)
        self.assertEqual(config.log_level, "debug")

    def test_invalid_safety_values_fail_closed(self):
        invalid = [
            {"SIMULATOR_PORT": "0"},
            {"SIMULATOR_PORT": "abc"},
            {"SIMULATOR_OUTPUT_COUNT": "0"},
            {"SIMULATOR_INITIAL_TEMPERATURE": "nan"},
            {"SIMULATOR_INITIAL_SETPOINT": "1000"},
            {"SIMULATOR_MIN_TEMPERATURE": "20", "SIMULATOR_MAX_TEMPERATURE": "10"},
            {"SIMULATOR_LOG_LEVEL": "TRACE"},
        ]
        for env in invalid:
            with self.subTest(env=env), self.assertRaises(ValueError):
                SimulatorConfig.from_env(env)


if __name__ == "__main__":
    unittest.main()
