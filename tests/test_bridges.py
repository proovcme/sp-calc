import json
from pathlib import Path
import subprocess
import sys
import unittest

from sp_calc import linear_psi, point_chi, surface_heat_flow_w, wall_resistance


CONDITIONS = dict(indoor_c=20, outdoor_c=-28, thermal_inertia=5)
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "wall-i-fields.json"


class BridgeTests(unittest.TestCase):
    def test_appendix_i_and_cli(self):
        output = subprocess.check_output([sys.executable, "-m", "sp_calc", "--wall", str(EXAMPLE),
                                          "--indoor-c", "20", "--period-mean-c", "-1.7", "--days", "202"])
        report = json.loads(output)
        wall = report["wall"]
        self.assertEqual([round(x["psi_w_mk"], 3) for x in wall["linear_bridges"]], [0.104, 0.094])
        self.assertEqual([round(x["chi_w_k"], 4) for x in wall["point_bridges"]], [0.0052, 0.0048])
        self.assertEqual(round(wall["u_reduced_w_m2k"], 3), 0.364)
        self.assertEqual(round(wall["r_reduced_m2k_w"], 2), 2.75)
        self.assertFalse(report["comparison"]["meets_element_requirement"])

        # Replacing fields with their exact coefficients gives the same wall report.
        geometry = report["inputs"]["wall"]
        for group, key in [("linear_bridges", "psi_w_mk"), ("point_bridges", "chi_w_k")]:
            for item, result in zip(geometry[group], wall[group]):
                del item["field"]
                item[key] = result[key]
        self.assertEqual(wall_resistance(**geometry), wall)

    def test_formula_g10_appendix_i_and_two_parts(self):
        concrete = dict(area_per_m_m2_m=0.532, resistance_m2k_w=3.64)
        psi = linear_psi(**CONDITIONS, model_w_m=12, reference_sections=[concrete])
        self.assertAlmostEqual(psi, 12/48 - 0.532/3.64)
        self.assertEqual(round(psi, 3), 0.104)
        parts = [dict(area_per_m_m2_m=0.4, resistance_m2k_w=2),
                 dict(area_per_m_m2_m=0.6, resistance_m2k_w=3)]
        self.assertAlmostEqual(linear_psi(**CONDITIONS, model_w_m=24, reference_sections=parts), 0.1)
        self.assertAlmostEqual(linear_psi(**CONDITIONS, model_w_m=24, reference_flows_w_m=[9.6, 9.6]), 0.1)

    def test_signed_excess_and_zero(self):
        self.assertAlmostEqual(point_chi(**CONDITIONS, model_w=1.65, reference_w=1.9), -0.25/48)
        self.assertEqual(point_chi(**CONDITIONS, model_w=1, reference_w=1), 0)
        self.assertAlmostEqual(linear_psi(**CONDITIONS, model_w_m=6, reference_flows_w_m=[7]), -1/48)

    def test_heat_flow_on_each_surface(self):
        self.assertEqual(surface_heat_flow_w(alpha_w_m2k=8, area_m2=2, air_c=20, mean_surface_c=19), 16)
        self.assertEqual(surface_heat_flow_w(alpha_w_m2k=16, area_m2=2, air_c=-28, mean_surface_c=-27.5), -16)

    def test_applicability_and_input_units(self):
        for changes in [dict(thermal_inertia=8.5), dict(thermal_inertia=0), dict(indoor_c=-28),
                        dict(outdoor_c=21), dict(thermal_inertia=float("nan")), dict(model_w=-1),
                        dict(reference_w=True), dict(model_w=float("inf"))]:
            args = dict(CONDITIONS, model_w=2, reference_w=1)
            args.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                point_chi(**args)
        for kwargs in [{}, dict(reference_sections=[]), dict(reference_flows_w_m=[1, 2, 3]),
                       dict(reference_flows_w_m=[-1]), dict(reference_flows_w_m=[1], reference_sections=[]),
                       dict(reference_sections=[dict(area_per_m_m2_m=1, resistance_m2k_w=0)])]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                linear_psi(**CONDITIONS, model_w_m=2, **kwargs)

    def test_wall_rejects_missing_or_ambiguous_source(self):
        for group, key in [("linear_bridges", "psi_w_mk"), ("point_bridges", "chi_w_k")]:
            for mode in ("missing", "both", "wrong_dimension"):
                data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
                bridge = data[group][0]
                if mode == "missing":
                    del bridge["field"]
                elif mode == "both":
                    bridge[key] = 0.0
                else:
                    other = "point_bridges" if group == "linear_bridges" else "linear_bridges"
                    bridge["field"] = data[other][0]["field"]
                with self.subTest(group=group, mode=mode), self.assertRaises(ValueError):
                    wall_resistance(**data)
