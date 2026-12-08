import json
from pathlib import Path
import subprocess
import sys
import unittest

from sp_calc import compare_residential_wall, residential_wall_requirement, temperature_factor


class TemperatureFactorTests(unittest.TestCase):
    def test_appendix_k(self):
        basis = dict(indoor_c=20, period_mean_c=-3.1)
        self.assertAlmostEqual(temperature_factor(**basis, fragment_warm_side_c=18), 21.1 / 23.1)
        self.assertEqual(round(temperature_factor(**basis, fragment_warm_side_c=18), 3), 0.913)
        self.assertEqual(round(temperature_factor(**basis, fragment_cold_side_c=8), 3), 0.519)

    def test_default_and_boundary_differences(self):
        basis = dict(indoor_c=20, period_mean_c=0)
        self.assertEqual(temperature_factor(**basis), 1)
        self.assertEqual(temperature_factor(**basis, fragment_warm_side_c=22, fragment_cold_side_c=2), 1)
        self.assertEqual(temperature_factor(**basis, fragment_cold_side_c=20), 0)
        self.assertEqual(temperature_factor(**basis, fragment_warm_side_c=22), 1.1)

    def test_invalid_temperatures_and_coefficients(self):
        for args in [
            dict(indoor_c=0, period_mean_c=0),
            dict(indoor_c=0, period_mean_c=2),
            dict(indoor_c=20, period_mean_c=2, fragment_cold_side_c=21),
            dict(indoor_c=20, period_mean_c=2, fragment_warm_side_c=True),
            dict(indoor_c=20, period_mean_c=2, fragment_cold_side_c=float("nan")),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                temperature_factor(**args)
        for nt in [-1, float("inf"), True]:
            with self.subTest(nt=nt), self.assertRaises(ValueError):
                residential_wall_requirement(gsop=4000, nt=nt)

    def test_requirement_and_comparison(self):
        result = residential_wall_requirement(gsop=4000, nt=0.9)
        self.assertAlmostEqual(result["required_m2k_w"], 2.52)
        self.assertEqual(result["mp"], 1)
        self.assertEqual(residential_wall_requirement(gsop=4000, nt=0)["required_m2k_w"], 0)
        self.assertFalse(compare_residential_wall(gsop=4000, r_reduced_m2k_w=2.6)["meets_element_requirement"])
        self.assertTrue(compare_residential_wall(gsop=4000, r_reduced_m2k_w=2.6, nt=0.9)["meets_element_requirement"])

    def test_cli_with_and_without_wall(self):
        command = [sys.executable, "-m", "sp_calc", "--indoor-c", "20", "--period-mean-c", "-3.1",
                   "--days", "216", "--fragment-warm-side-c", "18"]
        report = json.loads(subprocess.check_output(command))
        self.assertEqual(report["inputs"]["indoor_c"], 20)
        self.assertEqual(report["inputs"]["fragment_warm_side_c"], 18)
        self.assertAlmostEqual(report["heating_degree_days_C_day_per_year"], 4989.6)
        self.assertAlmostEqual(report["requirement"]["required_m2k_w"], 2.8739478787878787)

        example = Path(__file__).resolve().parents[1] / "examples" / "wall-i-fields.json"
        wall_report = json.loads(subprocess.check_output([*command, "--wall", str(example)]))
        self.assertEqual(wall_report["comparison"]["nt"], report["requirement"]["nt"])
        self.assertEqual(wall_report["comparison"]["required_m2k_w"], report["requirement"]["required_m2k_w"])
        self.assertFalse(wall_report["comparison"]["meets_element_requirement"])
