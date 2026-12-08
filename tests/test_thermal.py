import json
import subprocess
import sys
import unittest

from sp_calc import heating_degree_days, residential_wall_base_resistance


class ResidentialWallTests(unittest.TestCase):
    def test_table_3_position_1_1_column_3(self):
        for gsop, expected in [(1000, 1.75), (2000, 2.1), (4000, 2.8), (6000, 3.5),
                               (8000, 4.2), (10000, 4.9), (12000, 5.6)]:
            with self.subTest(gsop=gsop):
                self.assertAlmostEqual(residential_wall_base_resistance(gsop), expected)

    def test_moscow(self):
        gsop = heating_degree_days(indoor_c=20, period_mean_c=-1.7, days=202)
        self.assertAlmostEqual(gsop, 4383.4)
        self.assertAlmostEqual(residential_wall_base_resistance(gsop), 2.93419)

    def test_period_limit(self):
        self.assertEqual(heating_degree_days(indoor_c=20, period_mean_c=8, days=100), 1200)

    def test_invalid_climate(self):
        for indoor, mean, days in [(20, -1, 0), (20, 0, 367), (20, 0, True), (20, 0, 1.5),
                                  (20, 9, 200), (5, 6, 200), (float("nan"), 2, 200)]:
            with self.subTest(inputs=(indoor, mean, days)), self.assertRaises(ValueError):
                heating_degree_days(indoor_c=indoor, period_mean_c=mean, days=days)

    def test_unsupported_gsop(self):
        for gsop in [999.999, 12000.001, float("inf"), float("nan"), True, "4000"]:
            with self.subTest(gsop=gsop), self.assertRaises(ValueError):
                residential_wall_base_resistance(gsop)

    def test_cli_report(self):
        output = subprocess.check_output([sys.executable, "-m", "sp_calc", "--indoor-c", "20",
                                          "--period-mean-c", "-1.7", "--days", "202"])
        report = json.loads(output)
        self.assertAlmostEqual(report["base_wall_resistance_m2_C_per_W"], 2.93419)
        self.assertEqual(report["source"]["code"], "СП 50.13330.2024")
        self.assertEqual(report["source"]["text_revision_status"], "unconfirmed")
