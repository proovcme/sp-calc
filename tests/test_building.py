import json
from math import sqrt
from pathlib import Path
import subprocess
import sys
import unittest

from sp_calc import building_thermal_characteristic, building_thermal_requirement, wall_resistance

ROOT = Path(__file__).resolve().parents[1]
TABLE_7 = [
    (150, 1.206, 0.892, 0.708, 0.541, 0.411),
    (300, 0.957, 0.708, 0.562, 0.429, 0.326),
    (600, 0.759, 0.562, 0.446, 0.341, 0.259),
    (1200, 0.606, 0.449, 0.356, 0.272, 0.207),
    (2500, 0.486, 0.360, 0.286, 0.218, 0.166),
    (6000, 0.391, 0.289, 0.229, 0.175, 0.133),
    (15000, 0.327, 0.242, 0.192, 0.146, 0.111),
    (50000, 0.277, 0.205, 0.162, 0.124, 0.094),
    (200000, 0.246, 0.182, 0.145, 0.111, 0.084),
]


class BuildingTests(unittest.TestCase):
    def test_exact_table_7_values(self):
        for volume, *values in TABLE_7:
            for gsop, expected in zip((1000, 3000, 5000, 8000, 12000), values):
                with self.subTest(volume=volume, gsop=gsop):
                    result = building_thermal_requirement(heated_volume_m3=volume, gsop=gsop)
                    self.assertEqual(result["basis"], "table_7")
                    self.assertEqual(result["required_w_m3k"], expected)

    def test_branches_and_minimum_formula(self):
        for volume, volume_factor in [(960, 4.74 / (960 ** (1 / 3))),
                                      (961, 0.16 + 10 / sqrt(961)),
                                      (250000, 0.16 + 10 / sqrt(250000))]:
            result = building_thermal_requirement(heated_volume_m3=volume, gsop=4500)
            self.assertEqual(result["basis"], "formula_5_5")
            self.assertAlmostEqual(result["required_w_m3k"], volume_factor / 1.195)
        floor = building_thermal_requirement(heated_volume_m3=250000, gsop=1000)
        self.assertEqual(floor["basis"], "formula_5_6")
        self.assertAlmostEqual(floor["required_w_m3k"], 8.5 / sqrt(1000))

    def test_outside_normative_domain(self):
        for volume, gsop in [(149, 5000), (600, 999), (600, 12001), (600, False), (float("inf"), 5000)]:
            with self.subTest(volume=volume, gsop=gsop), self.assertRaises(ValueError):
                building_thermal_requirement(heated_volume_m3=volume, gsop=gsop)

    def test_both_appendix_k_calculations_through_cli(self):
        # К.3 ссылается на (Ж.1); выражение в примере проверяется по (Д.1).
        for variant, published_h, published_k, passes in [
            ("initial", 6387, 0.187, False),
            ("improved", 5767, 0.168, True),
        ]:
            example = ROOT / "examples" / f"building-k-{variant}.json"
            completed = subprocess.check_output(
                [sys.executable, "-m", "sp_calc", "building", "calculate", str(example)]
            )
            report = json.loads(completed)["result"]
            with self.subTest(variant=variant):
                self.assertEqual(report["heated_volume_m3"], 34229)
                self.assertEqual(report["envelope_area_m2"], 12415)
                self.assertEqual(round(report["heat_loss_w_k"]), published_h)
                self.assertEqual(round(report["k_building_w_m3k"], 3), published_k)
                self.assertAlmostEqual(report["comparison"]["required_w_m3k"], 0.1700571189)
                self.assertEqual(report["comparison"]["meets_building_requirement"], passes)
                self.assertAlmostEqual(report["k_overall_w_m2k"] * report["compactness_m_inv"],
                                       report["k_building_w_m3k"])
                self.assertAlmostEqual(sum(row["share_pct"] for row in report["fragments"]), 100)

    def test_appendix_g_to_appendix_d_with_shared_nt(self):
        fields = json.loads((ROOT / "examples" / "wall-i-fields.json").read_text(encoding="utf-8"))
        wall = wall_resistance(**fields)
        reduced = building_thermal_characteristic(heated_volume_m3=2000, fragments=[
            dict(name="Контрольный фрагмент", area_m2=wall["area_m2"], r_reduced_m2k_w=wall["r_reduced_m2k_w"], nt=0.9),
        ])
        expanded = building_thermal_characteristic(
            heated_volume_m3=2000,
            planar_elements=[dict(name=p["name"], area_m2=p["area_m2"], r_conditional_m2k_w=p["r_m2k_w"], nt=0.9)
                             for p in wall["sections"]],
            linear_bridges=[dict(name=p["name"], length_m=p["length_m"], psi_w_mk=p["psi_w_mk"], nt=0.9)
                            for p in wall["linear_bridges"]],
            point_bridges=[dict(name=p["name"], count=p["count"], chi_w_k=p["chi_w_k"], nt=0.9)
                           for p in wall["point_bridges"]],
        )
        self.assertEqual(expanded["method"], "Д.4")
        self.assertAlmostEqual(expanded["k_building_w_m3k"], reduced["k_building_w_m3k"])

    def test_independent_element_temperature_factors_and_signed_bridge(self):
        report = building_thermal_characteristic(
            heated_volume_m3=150,
            planar_elements=[dict(name="Стена", area_m2=100, r_conditional_m2k_w=2, nt=0.5)],
            linear_bridges=[dict(name="Стык", length_m=10, psi_w_mk=-0.2, nt=0.25)],
            point_bridges=[dict(name="Крепление", count=10, chi_w_k=0.1)],
        )
        self.assertEqual(report["heat_loss_w_k"], 25.5)
        self.assertEqual(report["linear_bridges"][0]["heat_loss_w_k"], -0.5)

    def test_limit_is_inclusive_and_zero_heat_shares_are_undefined(self):
        # kоб,тр = 0.708 at (150 m³, 5000 °C·days/year).
        fragment = dict(name="Тест границы", area_m2=106.2, r_reduced_m2k_w=1)
        result = building_thermal_characteristic(heated_volume_m3=150, gsop=5000, fragments=[fragment])
        self.assertTrue(result["comparison"]["meets_building_requirement"])
        self.assertEqual(result["comparison"]["margin_w_m3k"], 0)
        higher = dict(fragment, area_m2=106.2000000001)
        result = building_thermal_characteristic(heated_volume_m3=150, gsop=5000, fragments=[higher])
        self.assertFalse(result["comparison"]["meets_building_requirement"])
        isolated = building_thermal_characteristic(heated_volume_m3=150, fragments=[dict(fragment, nt=0)])
        self.assertEqual(isolated["k_building_w_m3k"], 0)
        self.assertIsNone(isolated["fragments"][0]["share_pct"])

    def test_invalid_or_mixed_geometry(self):
        valid = dict(name="Стена", area_m2=100, r_reduced_m2k_w=2)
        for kwargs in [dict(fragments=[]), dict(fragments=[valid], linear_bridges=[]),
                       dict(fragments=[dict(valid, nt=-1)]), dict(fragments=[dict(valid, r_reduced_m2k_w=0)]),
                       dict(fragments=[dict(valid, r_conditional_m2k_w=2)])]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                building_thermal_characteristic(heated_volume_m3=150, **kwargs)
