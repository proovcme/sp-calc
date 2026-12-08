import json
from pathlib import Path
import subprocess
import sys
import unittest

from sp_calc import linear_psi, point_chi, wall_resistance, wall_thermal_inertia

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "wall-i-fields.json"


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def layer(thickness, conductivity, absorption, **options):
    return dict(thickness_m=thickness, conductivity_w_mk=conductivity, heat_absorption_w_m2k=absorption, **options)


class InertiaTests(unittest.TestCase):
    def test_control_cli_and_per_section_breakdown(self):
        report = json.loads(subprocess.check_output([sys.executable, "-m", "sp_calc", "--wall", str(EXAMPLE),
                                                     "--indoor-c", "20", "--period-mean-c", "-1.7", "--days", "202"]))
        concrete, brick = report["wall"]["sections"]
        self.assertAlmostEqual(concrete["thermal_inertia"], 4.860799, places=6)
        self.assertAlmostEqual(brick["thermal_inertia"], 5.661951, places=6)
        for actual, expected in zip(brick["layer_thermal_inertia"], [0.238495, 3.123457, 2.3]):
            self.assertAlmostEqual(actual, expected, places=6)
        self.assertEqual(round(report["wall"]["r_reduced_m2k_w"], 2), 2.75)

    def test_service_factor_and_films_excluded(self):
        # 0.1/0.04 × 0.6 = 1.5 regardless of γ used for R.
        self.assertEqual(wall_thermal_inertia([layer(0.1, 0.04, 0.6, service_factor=0.8)]), 1.5)

    def test_air_gaps_and_exterior_cladding(self):
        inner = layer(0.1, 0.04, 0.6)
        outer = layer(0.1, 1, 12)
        self.assertEqual(wall_thermal_inertia([inner, {"air_gap": "closed"}, outer]), 2.7)
        self.assertEqual(wall_thermal_inertia([inner, {"air_gap": "ventilated_to_outdoors"}, outer]), 1.5)

    def test_strict_limit_for_both_coefficient_functions(self):
        for thickness, passes in [(0.578, False), (0.577999, True), (0.578001, False)]:
            # At the boundary, 0.578 / 0.68 × 10 = 8.5 exactly in decimal.
            conditions = dict(indoor_c=20, outdoor_c=-28, layers=[layer(thickness, 0.68, 10)])
            for fn, args in [(point_chi, dict(model_w=2, reference_w=1)),
                             (linear_psi, dict(model_w_m=2, reference_flows_w_m=[1]))]:
                with self.subTest(fn=fn.__name__, thickness=thickness):
                    if passes:
                        self.assertAlmostEqual(fn(**conditions, **args), 1/48)
                    else:
                        with self.assertRaisesRegex(ValueError, "8,5"):
                            fn(**conditions, **args)

    def test_each_bridge_checks_its_own_section(self):
        for group in ("linear_bridges", "point_bridges"):
            wall = example()
            bridge = wall[group][0]
            wall["linear_bridges"], wall["point_bridges"] = [], []
            wall[group] = [bridge]
            # High D in the other section cannot be averaged over the facade.
            wall["sections"][1]["layers"][1]["heat_absorption_w_m2k"] = 30
            wall_resistance(**wall)
            bridge["field"]["section_names"].append(wall["sections"][1]["name"])
            with self.assertRaisesRegex(ValueError, "8,5"):
                wall_resistance(**wall)

    def test_single_section_auto_and_conflicting_numeric_override(self):
        wall = example()
        wall["sections"] = wall["sections"][:1]
        for group in ("linear_bridges", "point_bridges"):
            wall[group] = wall[group][:1]
            del wall[group][0]["field"]["section_names"]
        self.assertAlmostEqual(wall_resistance(**wall)["sections"][0]["thermal_inertia"], 4.860799, places=6)
        wall["linear_bridges"][0]["field"]["thermal_inertia"] = 1
        with self.assertRaisesRegex(ValueError, "слоёв"):
            wall_resistance(**wall)

    def test_missing_ambiguous_or_incomplete_layer_data(self):
        for case in ("unknown", "duplicate", "unspecified", "missing_absorption"):
            wall = example()
            field = wall["linear_bridges"][0]["field"]
            if case == "unknown":
                field["section_names"] = ["missing"]
            elif case == "duplicate":
                wall["sections"][1]["name"] = wall["sections"][0]["name"]
            elif case == "unspecified":
                del field["section_names"]
            else:
                del wall["sections"][0]["layers"][0]["heat_absorption_w_m2k"]
            with self.subTest(case=case), self.assertRaises(ValueError):
                wall_resistance(**wall)
        for invalid in [[], [layer(0, 1, 1)], [layer(1, 0, 1)], [layer(1, 1, float("nan"))],
                        [layer(1, 1, -1)], [layer(1, 1, True)], [{"air_gap": "unknown"}]]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                wall_thermal_inertia(invalid)

    def test_version_03_numeric_input_still_runs(self):
        wall = example()
        for section in wall["sections"]:
            for material in section["layers"]:
                del material["heat_absorption_w_m2k"]
        for group in ("linear_bridges", "point_bridges"):
            for node in wall[group]:
                node["field"].pop("section_names")
                node["field"]["thermal_inertia"] = 5
        self.assertAlmostEqual(wall_resistance(**wall)["r_reduced_m2k_w"], 2.74712084)

    def test_limit_is_applied_before_json_rounding(self):
        # The exact rational sum is below 8.5, but nearest binary64 is 8.5.
        layers = [layer(8.499999999999998, 1, 1), layer(1.9e-15, 1, 1)]
        conditions = dict(indoor_c=20, outdoor_c=-28, layers=layers)
        self.assertEqual(wall_thermal_inertia(layers), 8.5)
        self.assertAlmostEqual(point_chi(**conditions, model_w=2, reference_w=1), 1/48)
