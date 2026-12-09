import json
from pathlib import Path
import subprocess
import sys
import unittest

from sp_calc import (
    annual_ground_heat_loss,
    buried_wall_resistance,
    dew_point,
    gate_resistance,
    ground_floor_resistance,
    rectangular_floor_zones,
    residential_glazing_mean_check,
    saturated_vapor_pressure,
    surface_temperature_check,
    uniform_buried_wall_zones,
)

ROOT = Path(__file__).resolve().parents[1]


class GroundTests(unittest.TestCase):
    def test_floor_zones_at_grade_and_below_grade(self):
        floor = dict(length_m=10, width_m=8)
        self.assertEqual(rectangular_floor_zones(**floor)["zone_areas_m2"], [56, 24, 0, 0])
        zones = rectangular_floor_zones(**floor, mean_buried_wall_height_m=2)
        self.assertEqual(zones["area_m2"], 80)
        self.assertEqual(zones["effective_strip_area_m2"], 36)
        self.assertEqual(zones["zone_areas_m2"], [68, 40, 8, 0])
        # Zone I can lie entirely inside the effective strip.
        self.assertEqual(rectangular_floor_zones(**floor, mean_buried_wall_height_m=6)["zone_areas_m2"],
                         [72, 68, 40, 8])
        self.assertEqual(rectangular_floor_zones(length_m=3, width_m=2)["zone_areas_m2"], [6, 0, 0, 0])

    def test_floor_formula_with_both_edge_terms_and_insulation(self):
        report = ground_floor_resistance(
            area_m2=40, zone_areas_m2=[28, 12, 0, 0], soil_conductivity_w_mk=0.8,
            insulation_thickness_m=0.04, insulation_conductivity_w_mk=0.04,
            grade_edges=[dict(length_m=9, psi_w_mk=0.1)],
            buried_edges=[dict(length_m=13, psi_w_mk=0.12)],
        )
        expected = 28 / 5.2 + 12 / 8.6 + 0.9 + 1.56
        self.assertAlmostEqual(report["heat_loss_w_k"], expected)
        self.assertAlmostEqual(report["r_reduced_m2k_w"], 40 / expected)

    def test_wall_zones_from_grade_and_annual_loss(self):
        self.assertEqual(uniform_buried_wall_zones(perimeter_m=36, depth_m=7.5)["zone_areas_m2"],
                         [72, 72, 72, 54])
        geometry = uniform_buried_wall_zones(perimeter_m=36, depth_m=3)
        wall = buried_wall_resistance(**geometry, insulation_thickness_m=0.08, insulation_conductivity_w_mk=0.04,
                                      grade_edges=[dict(length_m=36, psi_w_mk=0.05)])
        expected = 72 / 3.05 + 36 / 3.9 + 1.8
        self.assertAlmostEqual(wall["r_reduced_m2k_w"], 108 / expected)
        self.assertAlmostEqual(annual_ground_heat_loss(heat_loss_w_k=wall["heat_loss_w_k"],
                                                       mean_indoor_c=20, mean_outdoor_year_c=5),
                               expected * 15 * 8760 / 1000)
        self.assertEqual(annual_ground_heat_loss(heat_loss_w_k=10, mean_indoor_c=20,
                                                 mean_outdoor_year_c=10, days=366), 878.4)

    def test_bad_ground_inputs(self):
        geometry = dict(area_m2=8, zone_areas_m2=[8, 0, 0, 0], grade_edges=[])
        for changes in [dict(zone_areas_m2=[8, 0, 0]), dict(zone_areas_m2=[9, 0, 0, 0]),
                        dict(zone_areas_m2=[9, -1, 0, 0]), dict(insulation_thickness_m=0.1),
                        dict(soil_conductivity_w_mk=0)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                buried_wall_resistance(**{**geometry, **changes})


class EnclosureTests(unittest.TestCase):
    def test_gate_all_components_and_table_8(self):
        data = json.loads((ROOT / "examples" / "enclosure-gate.json").read_text(encoding="utf-8"))
        gate = gate_resistance(**data)
        self.assertAlmostEqual(gate["heat_loss_w_k"], 6 + 0.96 + 0.8 + 1.2 + 0.8 + 0.24)
        self.assertAlmostEqual(gate["r_reduced_m2k_w"], 1.2)
        self.assertEqual(gate["comparison"]["required_m2k_w"], 0.87)
        self.assertTrue(gate["comparison"]["meets_element_requirement"])

    def test_dew_point_and_humidity_selection(self):
        self.assertAlmostEqual(dew_point(indoor_c=20, relative_humidity_pct=60), 11.996, places=2)
        self.assertEqual(dew_point(indoor_c=-40, relative_humidity_pct=100), -40)
        with self.assertRaises(ValueError):
            saturated_vapor_pressure(temperature_c=46)
        with self.assertRaises(ValueError):
            dew_point(indoor_c=-40, relative_humidity_pct=99)
        for room, rh in [("residential", 55), ("kitchen", 60), ("bathroom", 65),
                         ("heated_service_basement", 75), ("other_public", 50)]:
            result = surface_temperature_check(indoor_c=20, min_surface_c=13, surface="opaque_enclosure",
                                               room_type=room)
            self.assertEqual(result["relative_humidity_pct"], rh)

    def test_vertical_glass_and_frame_thresholds(self):
        glazing = dict(indoor_c=20, surface="glazing", room_type="residential")
        self.assertTrue(surface_temperature_check(**glazing, min_surface_c=3,
                                                   glazing_angle_deg=45)["meets_requirement"])
        self.assertFalse(surface_temperature_check(**glazing, min_surface_c=3,
                                                    glazing_angle_deg=44.99)["meets_requirement"])
        self.assertTrue(surface_temperature_check(**glazing, min_surface_c=0, glazing_angle_deg=75,
                                                   industrial=True)["meets_requirement"])
        frame = surface_temperature_check(indoor_c=20, min_surface_c=6, glazing_angle_deg=90,
                                          surface="opaque_glazed_part", room_type="bathroom")
        self.assertEqual(frame["relative_humidity_pct"], 45)
        self.assertFalse(frame["meets_requirement"])

    def test_glazing_area_and_temperature_boundaries(self):
        self.assertFalse(residential_glazing_mean_check(indoor_c=20, external_glazing_fraction=0.5)["applies"])
        self.assertTrue(residential_glazing_mean_check(indoor_c=20, external_glazing_fraction=0.51,
                                                       mean_glazing_surface_c=12)["meets_requirement"])
        self.assertFalse(residential_glazing_mean_check(indoor_c=20, external_glazing_fraction=0.51,
                                                        mean_glazing_surface_c=11.9)["meets_requirement"])

    def test_cli_examples(self):
        for case, key, expected in [("ground-floor", "r_reduced_m2k_w", 1.66508034),
                                     ("buried-wall", "r_reduced_m2k_w", 3.11802355),
                                     ("gate", "r_reduced_m2k_w", 1.2),
                                     ("surface", "meets_requirement", False)]:
            path = ROOT / "examples" / f"enclosure-{case}.json"
            completed = subprocess.check_output([sys.executable, "-m", "sp_calc", "enclosure", case, str(path)])
            with self.subTest(case=case):
                self.assertAlmostEqual(json.loads(completed)["result"][key], expected)
