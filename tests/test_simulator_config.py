"""Environment configuration validation; no network or hardware access."""
import unittest

from VotschTechnikClimateChamber.simulator_config import SimulatorConfig


class SimulatorConfigTests(unittest.TestCase):
    def test_defaults_are_loopback_safe(self):
        config = SimulatorConfig.from_env({})
        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 2049)
        self.assertEqual(config.output_count, 16)
        self.assertEqual(config.ambient_temperature, 22.0)
        self.assertEqual(config.heating_rate_c_per_min, 2.0)
        self.assertEqual(config.cooling_rate_c_per_min, 1.5)
        self.assertEqual(config.thermal_time_constant_s, 300.0)
        self.assertEqual(config.admin_host, "127.0.0.1")
        self.assertEqual(config.admin_port, 8080)
        self.assertFalse(config.admin_enable_restart)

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
            "SIMULATOR_AMBIENT_TEMPERATURE": "20",
            "SIMULATOR_HEATING_RATE_C_PER_MIN": "3.0",
            "SIMULATOR_COOLING_RATE_C_PER_MIN": "1.2",
            "SIMULATOR_THERMAL_TIME_CONSTANT_S": "600",
            "SIMULATOR_AMBIENT_COUPLING_PER_MIN_PER_C": "0.01",
            "SIMULATOR_SETTLE_TOLERANCE_C": "0.1",
            "SIMULATOR_ADMIN_HOST": "0.0.0.0",
            "SIMULATOR_ADMIN_PORT": "8081",
            "SIMULATOR_ADMIN_ENABLE_RESTART": "true",
            "SIMULATOR_ADMIN_TOKEN": "secret",
        })
        self.assertEqual(config.host, "0.0.0.0")
        self.assertEqual(config.port, 2050)
        self.assertEqual(config.initial_temperature, 18.5)
        self.assertEqual(config.output_count, 8)
        self.assertEqual(config.ambient_temperature, 20.0)
        self.assertEqual(config.heating_rate_c_per_min, 3.0)
        self.assertEqual(config.cooling_rate_c_per_min, 1.2)
        self.assertEqual(config.thermal_time_constant_s, 600.0)
        self.assertEqual(config.ambient_coupling_per_min_per_c, 0.01)
        self.assertEqual(config.settle_tolerance_c, 0.1)
        self.assertEqual(config.admin_host, "0.0.0.0")
        self.assertEqual(config.admin_port, 8081)
        self.assertTrue(config.admin_enable_restart)
        self.assertEqual(config.admin_token, "secret")
        self.assertEqual(config.log_level, "debug")

    def test_boolean_thermal_settings_are_rejected(self):
        with self.assertRaises(ValueError):
            SimulatorConfig(heating_rate_c_per_min=True)

    def test_invalid_safety_values_fail_closed(self):
        invalid = [
            {"SIMULATOR_PORT": "0"},
            {"SIMULATOR_PORT": "abc"},
            {"SIMULATOR_OUTPUT_COUNT": "0"},
            {"SIMULATOR_INITIAL_TEMPERATURE": "nan"},
            {"SIMULATOR_INITIAL_SETPOINT": "1000"},
            {"SIMULATOR_MIN_TEMPERATURE": "20", "SIMULATOR_MAX_TEMPERATURE": "10"},
            {"SIMULATOR_LOG_LEVEL": "TRACE"},
            {"SIMULATOR_HEATING_RATE_C_PER_MIN": "0"},
            {"SIMULATOR_COOLING_RATE_C_PER_MIN": "inf"},
            {"SIMULATOR_THERMAL_TIME_CONSTANT_S": "2"},
            {"SIMULATOR_AMBIENT_COUPLING_PER_MIN_PER_C": "-1"},
            {"SIMULATOR_SETTLE_TOLERANCE_C": "6"},
            {"SIMULATOR_ADMIN_PORT": "0"},
            {"SIMULATOR_ADMIN_ENABLE_RESTART": "sometimes"},
        ]
        for env in invalid:
            with self.subTest(env=env), self.assertRaises(ValueError):
                SimulatorConfig.from_env(env)


if __name__ == "__main__":
    unittest.main()
