"""Deterministic thermal model and chamber-state transition tests."""
import unittest

from VotschTechnikClimateChamber.thermal_model import ThermalModel
from VotschTechnikClimateChamber.simulator import SimulatorState


class ThermalModelTests(unittest.TestCase):
    def make_model(self, **overrides):
        values = dict(
            temperature_c=25.0, setpoint_c=25.0, ambient_temperature_c=22.0,
            heating_rate_c_per_min=2.0, cooling_rate_c_per_min=1.5,
            thermal_time_constant_s=300.0,
            ambient_coupling_per_min_per_c=0.02, settle_tolerance_c=0.05,
        )
        values.update(overrides)
        return ThermalModel(**values)

    def test_heating_is_not_instantaneous_and_is_rate_limited(self):
        model = self.make_model(setpoint_c=35.0)
        model.running = True
        rate = model.advance(60)
        self.assertGreater(model.temperature_c, 25.0)
        self.assertLess(model.temperature_c, 35.0)
        self.assertGreater(rate, 0.0)
        self.assertLessEqual(rate, 2.01)

    def test_cooling_is_not_instantaneous_and_uses_separate_rate(self):
        model = self.make_model(setpoint_c=15.0)
        model.running = True
        rate = model.advance(60)
        self.assertLess(model.temperature_c, 25.0)
        self.assertGreater(model.temperature_c, 15.0)
        self.assertLess(rate, 0.0)

    def test_reaches_stable_setpoint_equilibrium(self):
        model = self.make_model(setpoint_c=35.0)
        model.running = True
        for _ in range(30):
            model.advance(60)
        self.assertTrue(model.setpoint_reached)
        self.assertEqual(model.temperature_c, 35.0)
        held = model.advance(300)
        self.assertEqual(model.temperature_c, 35.0)
        self.assertEqual(held, 0.0)

    def test_stopped_chamber_passively_moves_toward_ambient(self):
        model = self.make_model(temperature_c=25.0, setpoint_c=25.0)
        model.advance(60)
        self.assertLess(model.temperature_c, 25.0)
        self.assertGreater(model.temperature_c, 22.0)

    def test_invalid_time_and_model_parameters_fail_closed(self):
        model = self.make_model()
        for elapsed in (-1, float("nan"), float("inf"), True):
            with self.subTest(elapsed=elapsed), self.assertRaises(ValueError):
                model.advance(elapsed)
        for kwargs in (
            {"heating_rate_c_per_min": 0},
            {"cooling_rate_c_per_min": 21},
            {"thermal_time_constant_s": 1},
            {"ambient_coupling_per_min_per_c": -0.1},
            {"settle_tolerance_c": 0},
            {"heating_rate_c_per_min": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.make_model(**kwargs)


class SimulatorStateTests(unittest.TestCase):
    def test_idle_heating_reached_stopped_transitions_and_outputs(self):
        state = SimulatorState(initial_temperature=25, initial_setpoint=35)
        self.assertEqual(state.status, "IDLE")
        state.execute("14001", ["1", "1"])
        self.assertEqual(state.status, "RUNNING")
        state.advance(60)
        self.assertEqual(state.status, "HEATING")
        self.assertTrue(state.outputs[1])
        self.assertTrue(state.outputs[2])
        self.assertFalse(state.outputs[3])
        self.assertFalse(state.outputs[4])

        state.advance(1800)
        self.assertEqual(state.status, "SETPOINT_REACHED")
        self.assertTrue(state.outputs[4])
        state.execute("14001", ["1", "0"])
        self.assertEqual(state.status, "STOPPED")
        self.assertFalse(state.outputs[1])
        self.assertFalse(state.outputs[2])
        self.assertFalse(state.outputs[3])
        self.assertFalse(state.outputs[4])

    def test_cooling_state_and_indicator(self):
        state = SimulatorState(initial_temperature=25, initial_setpoint=15)
        state.execute("14001", ["1", "1"])
        state.advance(60)
        self.assertEqual(state.status, "COOLING")
        self.assertFalse(state.outputs[2])
        self.assertTrue(state.outputs[3])

    def test_simulator_output_names_are_explicitly_software_only(self):
        state = SimulatorState()
        for number in range(1, 17):
            self.assertIn("software only", state.output_names[number])

    def test_small_output_count_does_not_require_optional_indicators(self):
        state = SimulatorState(output_count=1)
        state.execute("14001", ["1", "1"])
        state.advance(30)
        self.assertTrue(state.outputs[1])

    def test_model_managed_outputs_cannot_be_manually_written(self):
        state = SimulatorState()
        for number in range(2, 7):
            with self.subTest(number=number), self.assertRaises(ValueError):
                state.execute("14001", [str(number), "1"])


if __name__ == "__main__":
    unittest.main()
