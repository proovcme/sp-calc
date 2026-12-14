import json
import subprocess
import sys
import unittest
from pathlib import Path

from sp_calc import (
    dormitory_inlet_load, dormitory_lighting_load, dormitory_socket_load, dormitory_stove_load,
)


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "sp256-dormitory.json"


class DormitoryLightingTests(unittest.TestCase):
    def test_feeder_demand_ranges(self):
        bounds = (5, 10, 15, 25, 50, 100, 200)
        demand = (1, .9, .85, .8, .7, .65, .6, .55)
        for i, bound in enumerate(bounds):
            for power, factor in ((bound, demand[i]), (bound + .01, demand[i + 1])):
                with self.subTest(power=power):
                    result = dormitory_lighting_load(installed_kw=power)
                    self.assertEqual(result["demand_factor"], factor)
                    self.assertAlmostEqual(result["calculated_kw"], power * factor)

    def test_room_group_uses_lighting_design_power(self):
        result = dormitory_lighting_load(installed_kw=12, circuit="room_group")
        self.assertEqual(result["clause"], "7.1.1")
        self.assertEqual(result["calculated_kw"], 12)


class DormitorySocketTests(unittest.TestCase):
    def test_socket_ranges(self):
        for count, specific, simultaneity in (
            (10, .1, 1), (11, .1, .9), (20, .1, .9), (21, .1, .8),
            (50, .1, .8), (51, .1, .7), (100, .1, .7), (101, .06, .6),
            (200, .06, .6), (201, .06, .5), (400, .06, .5), (401, .06, .4),
            (600, .06, .4), (651, .06, .35),
        ):
            with self.subTest(count=count):
                result = dormitory_socket_load(count=count)
                self.assertEqual(result["specific_kw_per_socket"], specific)
                self.assertEqual(result["simultaneity_factor"], simultaneity)
                self.assertAlmostEqual(result["calculated_kw"], specific * count * simultaneity)

    def test_gap_requires_an_explicit_project_value_and_basis(self):
        for count in (601, 625, 650):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "601–650"):
                dormitory_socket_load(count=count)
        with self.assertRaisesRegex(ValueError, "project_basis"):
            dormitory_socket_load(count=625, project_simultaneity_factor=.4)
        result = dormitory_socket_load(count=625, project_simultaneity_factor=.4, project_basis="Расчёт РН-1")
        self.assertAlmostEqual(result["calculated_kw"], 15)
        self.assertEqual(result["simultaneity_basis"], "Расчёт РН-1")
        with self.assertRaisesRegex(ValueError, "вне заданного диапазона"):
            dormitory_socket_load(count=600, project_simultaneity_factor=.4, project_basis="Расчёт РН-1")


class DormitoryStoveTests(unittest.TestCase):
    def test_stove_demand_nodes(self):
        for count, factor in ((1, 1), (2, .9), (20, .4), (100, .2), (200, .15)):
            with self.subTest(count=count):
                result = dormitory_stove_load(groups=[dict(count=count, burners=4, unit_kw=5)])
                self.assertEqual(result["demand_factor"], factor)
                self.assertAlmostEqual(result["calculated_kw"], 5 * count * factor)

    def test_burner_factor_changes_count_only_and_preserves_fraction(self):
        result = dormitory_stove_load(groups=[
            dict(count=1, burners=4, unit_kw=6),
            dict(count=1, burners=3, unit_kw=4),
            dict(count=1, burners=2, unit_kw=2),
        ])
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["equivalent_count"], 2.25)
        self.assertEqual(result["installed_kw"], 12)
        self.assertAlmostEqual(result["calculated_kw"], 12 * (.9 - .25 * .5 / 18))
        result = dormitory_stove_load(groups=[dict(count=1, burners=2, unit_kw=3)])
        self.assertEqual(result["equivalent_count"], .5)
        self.assertEqual(result["calculated_kw"], 3)

    def test_above_last_node_requires_project_demand(self):
        groups = [dict(count=201, burners=4, unit_kw=5)]
        with self.assertRaisesRegex(ValueError, "превышает 200"):
            dormitory_stove_load(groups=groups)
        result = dormitory_stove_load(groups=groups, project_demand_factor=.15, project_basis="Расчёт РН-2")
        self.assertAlmostEqual(result["calculated_kw"], 150.75)

    def test_rejects_non_table_burner_count_and_zero_power(self):
        for burners, power in ((1, 5), (5, 5), (4, 0), (False, 5)):
            with self.subTest(burners=burners, power=power), self.assertRaises(ValueError):
                dormitory_stove_load(groups=[dict(count=1, burners=burners, unit_kw=power)])


class DormitoryInletTests(unittest.TestCase):
    def test_inlet_example_and_cli(self):
        inputs = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        result = dormitory_inlet_load(**inputs)
        self.assertAlmostEqual(result["lighting_kw"], 12.2)
        self.assertAlmostEqual(result["sockets"]["calculated_kw"], 5.76)
        self.assertAlmostEqual(result["stoves"]["calculated_kw"], 62 * 61 / 90)
        self.assertAlmostEqual(result["calculated_kw"], 50.986666666666665)
        cli = subprocess.run([sys.executable, "-m", "sp_calc", "electrical", "dormitory", str(EXAMPLE)],
                             capture_output=True, check=True, text=True)
        data = json.loads(cli.stdout)
        self.assertEqual(result, data["result"])
        self.assertIn("7.1.6", data["source"]["clauses"])

    def test_single_kind_and_common_lighting_without_basis(self):
        with self.assertRaisesRegex(ValueError, "двух видов"):
            dormitory_inlet_load(sockets={"count": 100})
        with self.assertRaisesRegex(ValueError, "common_lighting.basis"):
            dormitory_inlet_load(common_lighting={"calculated_kw": 2}, sockets={"count": 100})
        result = dormitory_inlet_load(general_lighting_installed_kw=6, sockets={"count": 10})
        self.assertIsNone(result["common_lighting"])
        self.assertIsNone(result["stoves"])
        self.assertAlmostEqual(result["calculated_kw"], 4.8)
