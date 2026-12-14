import json
import subprocess
import sys
import unittest
from pathlib import Path

from sp_calc import (
    public_cleaning_load, public_combined_load, public_complex_power_load, public_dishwasher_load,
    public_hall_load, public_inlet_load, public_kitchen_load, public_light_and_socket_load,
    public_lighting_load, public_power_factor, public_power_load, public_socket_load,
)


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class PublicLightingTests(unittest.TestCase):
    def test_table_7_6_and_interpolation(self):
        for row, at_25, at_37_5 in (
            (1, .6, .55), (2, .8, .775), (3, .85, .825), (4, .9, .875),
            (5, 1, 1), (6, .75, .725), (7, .7, .675),
        ):
            with self.subTest(row=row):
                self.assertAlmostEqual(public_lighting_load(installed_kw=25, table_row=row)["demand_factor"], at_25)
                self.assertAlmostEqual(public_lighting_load(installed_kw=37.5, table_row=row)["demand_factor"], at_37_5)
        self.assertAlmostEqual(public_lighting_load(installed_kw=450, table_row=3)["demand_factor"], .625)
        self.assertEqual(public_lighting_load(installed_kw=750, table_row=3)["demand_factor"], .6)

    def test_missing_lighting_cell_requires_basis(self):
        with self.assertRaisesRegex(ValueError, "7.6"):
            public_lighting_load(installed_kw=150, table_row=5)
        report = public_lighting_load(installed_kw=150, table_row=5,
                                      project_demand_factor=1, project_basis="Расчёт РН-5")
        self.assertEqual(report["demand_basis"], "Расчёт РН-5")
        self.assertEqual(report["calculated_kw"], 150)

    def test_special_lighting_circuits(self):
        for kind, factor in (("working_group", 1), ("emergency", 1), ("evacuation", 1),
                             ("display", 1), ("advertising", 1), ("stage_adjustable", .35), ("stage_fixed", .2)):
            with self.subTest(kind=kind):
                self.assertAlmostEqual(public_lighting_load(installed_kw=10, kind=kind)["calculated_kw"], 10 * factor)

    def test_socket_table_7_7_and_formula_8(self):
        networks = ("group", "feeder", "inlet")
        for table_row, factors in ((1, (1, .2, .1)), (2, (1, .4, .2))):
            for network, factor in zip(networks, factors):
                with self.subTest(table_row=table_row, network=network):
                    result = public_socket_load(count=100, table_row=table_row, network=network)
                    self.assertAlmostEqual(result["calculated_kw"], 6 * factor)
        self.assertAlmostEqual(public_light_and_socket_load(lighting_kw=10, sockets_kw=1.2)["calculated_kw"], 11.2)


class PublicPowerTests(unittest.TestCase):
    def test_table_7_8_gap_and_largest_receiver(self):
        self.assertEqual(public_power_load(table_row=13, receiver_powers_kw=[10, 4, 4])["calculated_kw"], 10)
        self.assertEqual(public_power_load(table_row=13, receiver_powers_kw=[2])["demand_factor"], 1)
        self.assertEqual(public_power_load(table_row=9, receiver_powers_kw=[2] * 6)["demand_factor"], .4)
        for count in (4, 5):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "4–5"):
                public_power_load(table_row=13, receiver_powers_kw=[5] * count)
        result = public_power_load(table_row=13, receiver_powers_kw=[5] * 4,
                                   project_demand_factor=.4, project_basis="Расчёт РН-1")
        self.assertEqual(result["calculated_kw"], 8)
        self.assertEqual(result["demand_basis"], "Расчёт РН-1")

    def test_cross_references_to_tables_7_4_and_7_5(self):
        self.assertEqual(public_power_load(table_row=5, receiver_powers_kw=[15, 15, 15])["demand_factor"], .9)
        self.assertEqual(public_power_load(table_row=5, receiver_powers_kw=[31, 31, 31])["demand_factor"], .75)
        self.assertEqual(public_power_load(table_row=4, receiver_powers_kw=[10] * 5,
                                           equipment_table_row=3)["demand_factor"], .7)
        with self.assertRaisesRegex(ValueError, "7.5"):
            public_power_load(table_row=5, receiver_powers_kw=[29, 31, 29])
        lift = public_power_load(table_row=6, receiver_powers_kw=[11, 11], floors=12)
        self.assertAlmostEqual(lift["calculated_kw"], 19.8)
        self.assertEqual(lift["formula"], "(5)")

    def test_cleaning_hall_and_complex(self):
        self.assertEqual(public_cleaning_load(three_phase=True)["calculated_kw"], 9)
        self.assertEqual(public_cleaning_load(three_phase=False)["unit_kw"], 2)
        hall = public_hall_load(hall_lighting_kw=13, stage_lighting_kw=10, projectors_kw=[6, 8], audio_kw=7)
        self.assertEqual(hall["calculated_kw"], 15)
        self.assertEqual(hall["largest_projector_kw"], 8)
        self.assertEqual(public_complex_power_load(functional_groups_kw=[20, 1])["calculated_kw"], 20)
        self.assertAlmostEqual(public_complex_power_load(functional_groups_kw=[20, 20])["calculated_kw"], 34)

    def test_power_factors(self):
        self.assertEqual(public_power_factor(category="school_with_kitchen")["power_factor"], .95)
        self.assertEqual(public_power_factor(category="engineering_motor", motor_unit_kw=4)["power_factor"], .75)
        self.assertEqual(public_power_factor(category="engineering_motor", motor_unit_kw=4.01)["power_factor"], .85)
        with self.assertRaisesRegex(ValueError, "project_basis"):
            public_power_factor(category="gas_discharge_sign", project_value=.37)
        result = public_power_factor(category="gas_discharge_sign", project_value=.37, project_basis="Паспорт")
        self.assertEqual(result["power_factor"], .37)


class KitchenTests(unittest.TestCase):
    def test_load_formulas_and_dishwasher_scope(self):
        inputs = dict(thermal_powers_kw=[12, 10, 6, 6, 6], service_groups=[{"receiver_powers_kw": [3, 3]}])
        result = public_kitchen_load(**inputs, dishwashers={"water_supply": "cold", "receiver_powers_kw": [9, 9]})
        self.assertAlmostEqual(result["technology_and_dishwasher_feeder"]["calculated_kw"], 35.7)
        self.assertAlmostEqual(result["power_inlet"]["calculated_kw"], 33.6)
        institutional = public_kitchen_load(**inputs, institutional_inlet=True)
        self.assertAlmostEqual(institutional["power_inlet"]["calculated_kw"], 23.52)
        self.assertEqual(institutional["technology_and_dishwasher_feeder"]["calculated_kw"], 30)

    def test_kitchen_uses_count_of_thermal_receivers(self):
        result = public_kitchen_load(thermal_powers_kw=[10] * 4, other_technology_powers_kw=[3, 4])
        self.assertEqual(result["technology"]["thermal_count"], 4)
        self.assertAlmostEqual(result["technology"]["demand_factor"], .8)
        self.assertAlmostEqual(result["technology"]["calculated_kw"], 37.6)
        for count, factor in ((60, .3), (100, .3), (110, .275), (120, .25), (121, .25)):
            with self.subTest(count=count):
                result = public_kitchen_load(thermal_powers_kw=[2] * count)
                self.assertAlmostEqual(result["technology"]["demand_factor"], factor)

    def test_dishwasher_water_and_count(self):
        result = public_dishwasher_load(water_supply="hot", receiver_powers_kw=[10])
        self.assertEqual(result["calculated_kw"], 6.5)
        result = public_dishwasher_load(water_supply="cold", receiver_powers_kw=[10, 10, 10])
        self.assertEqual(result["calculated_kw"], 25.5)
        with self.assertRaisesRegex(ValueError, "7.10"):
            public_dishwasher_load(water_supply="hot", receiver_powers_kw=[5] * 4)


class PublicInletTests(unittest.TestCase):
    def test_combined_boundaries_and_air_conditioning(self):
        for lighting, expected in ((19, 1), (20, .95), (75, .95), (76, .9),
                                   (140, .9), (141, .95), (250, .95), (251, 1)):
            with self.subTest(lighting=lighting):
                report = public_combined_load(lighting_and_sockets_kw=lighting, power_kw=100, table_row=2)
                self.assertEqual(report["noncoincidence_factor"], expected)
        report = public_combined_load(lighting_and_sockets_kw=30, power_kw=40, cooling_kw=40, table_row=1)
        self.assertEqual(report["noncoincidence_factor"], .85)
        self.assertAlmostEqual(report["cooling_participation_factor"], .5)
        self.assertAlmostEqual(report["calculated_kw"], 76.5)

    def test_examples_on_python_and_cli(self):
        for name, kw in (("school", 52.6015), ("hotel", 93.16)):
            with self.subTest(name=name):
                path = EXAMPLES / f"sp256-public-{name}.json"
                args = json.loads(path.read_text(encoding="utf-8"))
                report = public_inlet_load(**args)
                self.assertAlmostEqual(report["calculated_kw"], kw)
                cli = subprocess.run([sys.executable, "-m", "sp_calc", "electrical", "public-building", str(path)],
                                     capture_output=True, check=True, text=True)
                payload = json.loads(cli.stdout)
                self.assertEqual(payload["result"], report)
                self.assertIn("7.2.16", payload["source"]["clauses"])
        school = json.loads((EXAMPLES / "sp256-public-school.json").read_text(encoding="utf-8"))
        report = public_inlet_load(**school, education_dormitory_kw=40)
        self.assertAlmostEqual(report["calculated_kw"], 60.6015)
        self.assertEqual(report["fire_supply_line"]["calculated_kw"], 8)
