import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from .thermal import (
    heating_degree_days,
    residential_wall_base_resistance,
    residential_wall_requirement,
    temperature_factor,
)
from .wall import compare_residential_wall, wall_resistance


def main():
    source = json.loads(files("sp_calc").joinpath("source.json").read_text(encoding="utf-8"))
    if sys.argv[1:2] == ["norm-check"]:
        from .verification import norm_check
        return norm_check(sys.argv[2:], source)

    parser = argparse.ArgumentParser(description="Сопротивление наружной стены жилого здания по СП 50",
                                     epilog="Для онлайн-проверки оснований запустите python -m sp_calc norm-check")
    parser.add_argument("--indoor-c", type=float, required=True, help="расчётная температура внутри, °C")
    parser.add_argument("--period-mean-c", type=float, required=True, help="средняя температура периода ≤ 8 °C")
    parser.add_argument("--days", type=int, required=True, help="продолжительность того же периода, сут/год")
    parser.add_argument("--wall", type=Path, help="JSON с участками стены и узлами")
    parser.add_argument("--fragment-warm-side-c", type=float, help="средняя температура тёплой стороны фрагмента, °C")
    parser.add_argument("--fragment-cold-side-c", type=float, help="средняя температура холодной стороны фрагмента, °C")
    args = parser.parse_args()
    climate = dict(indoor_c=args.indoor_c, period_mean_c=args.period_mean_c, days=args.days)
    try:
        gsop = heating_degree_days(**climate)
        report = {
            "inputs": climate, "heating_degree_days_C_day_per_year": gsop,
            "base_wall_resistance_m2_C_per_W": residential_wall_base_resistance(gsop), "source": source,
        }
        nt = 1.0
        if args.fragment_warm_side_c is not None or args.fragment_cold_side_c is not None:
            fragment = dict(fragment_warm_side_c=args.fragment_warm_side_c,
                            fragment_cold_side_c=args.fragment_cold_side_c)
            nt = temperature_factor(indoor_c=args.indoor_c, period_mean_c=args.period_mean_c, **fragment)
            report["inputs"].update({key: value for key, value in fragment.items() if value is not None})
            if args.wall is None:
                report["requirement"] = residential_wall_requirement(gsop=gsop, nt=nt)
        if args.wall is not None:
            wall_input = json.loads(args.wall.read_text(encoding="utf-8"))
            wall = wall_resistance(**wall_input)
            report["inputs"]["wall"] = wall_input
            report["wall"] = wall
            report["comparison"] = compare_residential_wall(gsop=gsop, r_reduced_m2k_w=wall["r_reduced_m2k_w"], nt=nt)
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, TypeError, ArithmeticError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
