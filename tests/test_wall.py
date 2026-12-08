import json
from pathlib import Path
import subprocess
import sys
import unittest

from sp_calc import compare_residential_wall, wall_resistance

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "wall-i.json"


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class WallTests(unittest.TestCase):
    def test_appendix_i(self):
        wall = wall_resistance(**example())
        self.assertEqual(wall["area_m2"], 2129)
        self.assertEqual([round(s["r_m2k_w"], 2) for s in wall["sections"]], [3.64, 3.82])
        self.assertEqual(round(wall["u_reduced_w_m2k"], 3), 0.364)
        self.assertEqual(round(wall["r_reduced_m2k_w"], 2), 2.75)
        self.assertEqual(round(wall["homogeneity_factor"], 2), 0.73)

    def test_homogeneous_and_service_factor(self):
        layer = dict(thickness_m=0.1, conductivity_w_mk=0.04, service_factor=0.8)
        wall = wall_resistance(sections=[dict(name="A", area_m2=10, layers=[layer])],
                               linear_bridges=[], point_bridges=[])
        self.assertAlmostEqual(wall["r_reduced_m2k_w"], 1/8.7 + 2.0 + 1/23)
        self.assertEqual(wall["homogeneity_factor"], 1)

    def test_geometry_scale_invariance(self):
        data = example()
        original = wall_resistance(**data)
        for group, field in [("sections", "area_m2"), ("linear_bridges", "length_m"), ("point_bridges", "count")]:
            for item in data[group]:
                item[field] *= 3
        self.assertAlmostEqual(wall_resistance(**data)["r_reduced_m2k_w"], original["r_reduced_m2k_w"])

    def test_comparison_does_not_round_to_pass(self):
        for r, passes in [(2.80001, True), (2.8, True), (2.79999, False)]:
            check = compare_residential_wall(gsop=4000, r_reduced_m2k_w=r)
            self.assertEqual(check["meets_element_requirement"], passes)
            self.assertAlmostEqual(check["margin_m2k_w"], r - 2.8)

    def test_invalid_geometry_and_missing_properties(self):
        for group, key, value in [("sections", "layers", []), ("sections", "area_m2", -1),
                                  ("point_bridges", "count", 1.5), ("point_bridges", "count", True),
                                  ("linear_bridges", "psi_w_mk", float("nan")),
                                  ("linear_bridges", "length_m", 0), ("sections", "layers", [{"lambda": 4}])]:
            data = example()
            data[group][0][key] = value
            with self.subTest(group=group, key=key, value=value), self.assertRaises(ValueError):
                wall_resistance(**data)
        data = example()
        data["sections"][0]["layers"][0]["conductivity_w_mk"] = 0
        with self.assertRaises(ValueError):
            wall_resistance(**data)
        data = example()
        data["linear_bridges"][0]["psi_w_mk"] = -100
        with self.assertRaises(ValueError):
            wall_resistance(**data)
        with self.assertRaises(ValueError):
            wall_resistance(sections=[], linear_bridges=[], point_bridges=[])

    def test_cli_moscow(self):
        output = subprocess.check_output([sys.executable, "-m", "sp_calc", "--wall", str(EXAMPLE),
                                          "--indoor-c", "20", "--period-mean-c", "-1.7", "--days", "202"])
        report = json.loads(output)
        self.assertAlmostEqual(report["comparison"]["required_m2k_w"], 2.93419)
        self.assertAlmostEqual(report["comparison"]["margin_m2k_w"], -0.18805, places=5)
        self.assertFalse(report["comparison"]["meets_element_requirement"])
