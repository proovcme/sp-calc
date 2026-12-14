import json
import subprocess
import sys
import unittest
from pathlib import Path

from sp_calc import (
    air_conditioning_load, air_conditioning_room_share, apartment_load, comfort_apartment_load,
    equipment_demand_factor, lift_load, power_group, residential_building_load,
)


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ApartmentTests(unittest.TestCase):
    def test_tables_and_interpolation(self):
        cases = [
            ("general", "natural_gas", .85, 2.8 - .5 / 3),
            ("general", "lpg_or_solid", 1.08, 3.4 - .5 / 3),
            ("general", "electric", 1.5, 5.1 - 1.3 / 3),
            ("moscow", "natural_gas", .69, 2.27 - .41 / 3),
            ("moscow", "electric", .97, 4.13 - 1.05 / 3),
            ("saint_petersburg", "natural_gas", .77, 2.5 - .5 / 3),
            ("saint_petersburg", "electric", 1.22, 4.2 - 1.05 / 3),
        ]
        for table, stove, at_100, at_7 in cases:
            for count, expected in ((100, at_100), (7, at_7)):
                with self.subTest(table=table, stove=stove, count=count):
                    result = apartment_load(count=count, stove=stove, table=table)
                    self.assertAlmostEqual(result["specific_kw_per_apartment"], expected)
                    self.assertAlmostEqual(result["calculated_kw"], count * expected)

    def test_apartment_boundaries_and_errors(self):
        self.assertEqual(apartment_load(count=1, stove="electric")["calculated_kw"], 10)
        self.assertEqual(apartment_load(count=5, stove="electric")["calculated_kw"], 50)
        self.assertEqual(apartment_load(count=1000, stove="electric")["specific_kw_per_apartment"], 1.19)
        self.assertEqual(apartment_load(count=2400, stove="electric", table="moscow")
                         ["specific_kw_per_apartment"], .59)
        invalid = [{"count": 1001}, {"count": True}, {"count": 5.0}, {"table": "unknown"},
                   {"phase_imbalance_percent": 15.01}, {"stove": "lpg_or_solid", "table": "moscow"}]
        for extra in invalid:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                apartment_load(**({"count": 6, "stove": "electric"} | extra))

    def test_formula_2a_and_apartment_factor(self):
        equipment = dict(installed_kw=20, demand_factor=.8, utilization_factor=.75, noncoincidence_factor=.5)
        self.assertAlmostEqual(power_group(**equipment)["calculated_kw"], 6)
        result = apartment_load(count=100, stove="electric", additional_groups=[equipment])
        self.assertAlmostEqual(result["calculated_kw"], 155.4)

    def test_comfort_minimum_and_heating(self):
        result = comfort_apartment_load(count=6, declared_kw_per_apartment=12, main_heating_kw=9,
                                        water_heating_kw=8, supplemental_floor_heating_kw=2)
        self.assertEqual(result["calculated_kw_per_apartment"], 10)
        self.assertAlmostEqual(result["calculated_kw"], 46.6)
        with self.assertRaisesRegex(ValueError, "7.3"):
            comfort_apartment_load(count=7, declared_kw_per_apartment=20)
        result = comfort_apartment_load(count=7, declared_kw_per_apartment=20, simultaneity_factor=.47)
        self.assertAlmostEqual(result["calculated_kw"], 7 * 13 * .47)
        self.assertEqual(result["simultaneity_basis"], "project")


class EquipmentTests(unittest.TestCase):
    def test_lift_count_and_height(self):
        self.assertAlmostEqual(lift_load(floors=11, motor_powers_kw=[11, 11])["calculated_kw"], 17.6)
        self.assertAlmostEqual(lift_load(floors=12, motor_powers_kw=[11, 11])["calculated_kw"], 19.8)
        self.assertAlmostEqual(lift_load(floors=12, motor_powers_kw=[10] * 8)["demand_factor"], .675)
        self.assertAlmostEqual(lift_load(floors=11, motor_powers_kw=[11] * 27)["demand_factor"], .35)
        self.assertEqual(lift_load(floors=6, motor_powers_kw=[9])["demand_basis"], "single_lift_full_power")

    def test_equipment_table(self):
        self.assertAlmostEqual(equipment_demand_factor(count=4, table_row=1), .85)
        self.assertAlmostEqual(equipment_demand_factor(count=4, table_row=1, large_motors=True), .725)
        self.assertEqual(equipment_demand_factor(count=200, table_row=5), .4)
        for count, row in ((4, 2), (1, 1), (2, 0), (201, 1)):
            with self.subTest(count=count, row=row), self.assertRaises(ValueError):
                equipment_demand_factor(count=count, table_row=row)

    def test_air_conditioning(self):
        self.assertEqual(air_conditioning_room_share(settlement_group=1, climate_subdistrict="IД"), .35)
        self.assertEqual(air_conditioning_room_share(settlement_group=2, climate_subdistrict="IVВ"), .75)
        with self.assertRaisesRegex(ValueError, "заданию"):
            air_conditioning_room_share(settlement_group=1, climate_subdistrict="IIА")
        result = air_conditioning_load(conditioned_rooms=10, mean_room_area_m2=20.5)
        self.assertTrue(result["used_default_0_9_kw_per_room"])
        self.assertAlmostEqual(result["calculated_kw"], 9 * .7 * .85)
        result = air_conditioning_load(conditioned_rooms=10, mean_room_area_m2=25, installed_kw=20)
        self.assertFalse(result["used_default_0_9_kw_per_room"])
        self.assertAlmostEqual(result["calculated_kw"], 14)


class BuildingTests(unittest.TestCase):
    def test_regional_correction(self):
        inputs = dict(apartments=dict(count=100, stove="electric"))
        self.assertAlmostEqual(residential_building_load(**inputs, region_group=1)["calculated_kw"], 121.5)
        self.assertAlmostEqual(residential_building_load(**inputs, region_group=2)["calculated_kw"], 136.5)
        with self.assertRaisesRegex(ValueError, "7.5а"):
            residential_building_load(**inputs, region_group=3)
        result = residential_building_load(**inputs, region_group=3, correction_kw_factor=.95,
                                           correction_basis="Утверждённые региональные данные")
        self.assertAlmostEqual(result["calculated_kw"], 142.5)
        with self.assertRaisesRegex(ValueError, "основание"):
            residential_building_load(**inputs, correction_kw_factor=.95)
        with self.assertRaisesRegex(ValueError, "7.1.10"):
            residential_building_load(apartments=dict(count=5, stove="electric"), region_group=2)
        with self.assertRaisesRegex(ValueError, "7.1.10"):
            residential_building_load(apartments=dict(count=100, stove="electric", table="moscow"), region_group=1)

    def test_spb_scenario(self):
        inputs = json.loads((EXAMPLES / "sp256-residential-spb.json").read_text())
        result = residential_building_load(**inputs)
        self.assertAlmostEqual(result["apartments"]["calculated_kw"], 129.2)
        self.assertAlmostEqual(result["common_power_kw"], 31.8)
        self.assertEqual(result["common_lighting"]["added_to_feeder_kw"], 0)
        self.assertAlmostEqual(result["calculated_kw"], 157.82)
        self.assertAlmostEqual(result["fire_supply_line"]["calculated_kw"], 13)

    def test_comfort_scenario_and_cli(self):
        path = EXAMPLES / "sp256-residential-comfort.json"
        report = subprocess.run([sys.executable, "-m", "sp_calc", "electrical", "residential", str(path)],
                                capture_output=True, check=True, text=True)
        data = json.loads(report.stdout)
        self.assertEqual(data["source"]["code"], "СП 256.1325800.2016")
        self.assertEqual(data["result"]["common_lighting"]["added_to_feeder_kw"], 2)
        self.assertAlmostEqual(data["result"]["calculated_kw"], 83.88)
