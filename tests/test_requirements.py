import json
import subprocess
import sys
import unittest

from sp_calc import (
    envelope_base_resistance,
    envelope_requirement,
    gate_requirement,
    heating_degree_days,
    special_element_requirement,
    temperature_drop_limit,
)


class EnvelopeRequirementTests(unittest.TestCase):
    def test_table_3_tabs_and_branches(self):
        for category, element, gsop, expected in [
            ("1.1", "skylight", 1000, 0.28),
            ("1.1", "skylight", 1100, 0.282),
            ("1.2", "glazing", 2000, 0.3),
            ("1.2", "glazing", 3000, 0.375),
            ("2", "roof_or_driveway", 5000, 3.1),
            ("3", "attic_basement_or_ground", 9000, 3.3),
            ("3", "glazing", 11000, 0.475),
            ("3", "glazing", 13000, 0.5),
            ("1.2", "glazing", 13000, 0.8),
            ("1.1", "wall", 500, 1.575),
            ("1.1", "roof_or_driveway", 13000, 8.7),
        ]:
            with self.subTest(category=category, element=element, gsop=gsop):
                self.assertAlmostEqual(envelope_base_resistance(gsop=gsop, category=category, element=element),
                                       expected)
        for category, element, gsop in [("2", "roof_or_driveway", 12001), ("1.2", "glazing", 999),
                                        ("invalid", "wall", 3000), ("3", "door", 3000),
                                        ("1.1", "wall", -1)]:
            with self.subTest(category=category, element=element, gsop=gsop), self.assertRaises(ValueError):
                envelope_base_resistance(gsop=gsop, category=category, element=element)

    def test_normative_resistance_and_period_threshold(self):
        with self.assertRaises(ValueError):
            heating_degree_days(indoor_c=20, period_mean_c=9, days=180)
        gsop = heating_degree_days(indoor_c=20, period_mean_c=9, days=180, period_limit_c=10)
        self.assertEqual(gsop, 1980)
        result = envelope_requirement(gsop=gsop, category="1.2", element="glazing", nt=0.9)
        self.assertEqual(result["base_m2k_w"], 0.3)
        self.assertAlmostEqual(result["required_m2k_w"], 0.27)

    def test_gate_thresholds(self):
        for area, values in [(8, (0.64, 0.81, 0.93)), (14, (0.69, 0.87, 0.99)), (15, (0.74, 0.93, 1.05))]:
            for gsop, wanted in zip((3500, 7000, 7000.01), values):
                self.assertEqual(gate_requirement(gsop=gsop, area_m2=area), wanted)

    def test_dew_point_cells(self):
        for row, element, indoor, dew, expected in [
            (3, "wall", 20, 10, 7), (3, "roof_or_attic", 20, 10, 6), (3, "wall", 20, 16, 4),
            (4, "roof_or_attic", 20, 10, 8), (2, "skylight", 20, 10, 10),
        ]:
            self.assertEqual(temperature_drop_limit(row=row, element=element, indoor_c=indoor, dew_point_c=dew),
                             expected)
        self.assertIsNone(temperature_drop_limit(row=4, element="skylight"))
        with self.assertRaises(ValueError):
            temperature_drop_limit(row=3, element="wall")

    def test_reconstruction_door_partition_and_industrial(self):
        for case, indoor, cold, expected in [
            ("reconstruction", 20, -25, 45 / 34.8),
            ("opaque_entrance_door", 20, -25, 27 / 34.8),
            ("partition", 20, 11, 9 / 34.8),
        ]:
            result = special_element_requirement(case=case, row=1, indoor_c=indoor, cold_side_c=cold)
            self.assertAlmostEqual(result["required_m2k_w"], expected)
        with self.assertRaises(ValueError):
            special_element_requirement(case="partition", row=1, indoor_c=20, cold_side_c=12)
        industrial = dict(case="high_heat_industrial", row=5, indoor_c=20, cold_side_c=-25)
        self.assertAlmostEqual(special_element_requirement(
            **industrial, sensible_surplus_w_m3=24, relative_humidity_pct=50)["required_m2k_w"], 45 / 104.4)
        for force, rh in [(23, 50), (24, 50.01)]:
            with self.assertRaises(ValueError):
                special_element_requirement(**industrial, sensible_surplus_w_m3=force, relative_humidity_pct=rh)

    def test_cli_normal_and_special_requirements(self):
        cli = [sys.executable, "-m", "sp_calc"]
        normal = subprocess.check_output(cli + ["--category", "1.2", "--element", "glazing", "--period-limit-c",
                                                 "10", "--indoor-c", "20", "--period-mean-c", "5", "--days", "200"])
        self.assertAlmostEqual(json.loads(normal)["requirement"]["required_m2k_w"], 0.375)
        gate = subprocess.check_output(cli + ["special-requirement", "gate", "--gsop", "3500", "--area-m2", "8"])
        self.assertEqual(json.loads(gate)["requirement"]["required_m2k_w"], 0.64)
        special = subprocess.check_output(cli + ["special-requirement", "opaque_entrance_door", "--row", "1",
                                                  "--indoor-c", "20", "--cold-side-c", "-25"])
        self.assertAlmostEqual(json.loads(special)["requirement"]["required_m2k_w"], 27 / 34.8)
