import argparse
import json
from importlib.resources import files

from .thermal import heating_degree_days, residential_wall_base_resistance


def main():
    parser = argparse.ArgumentParser(description="Базовое сопротивление наружной стены жилого здания по СП 50")
    parser.add_argument("--indoor-c", type=float, required=True, help="расчётная температура внутри, °C")
    parser.add_argument("--period-mean-c", type=float, required=True, help="средняя температура периода ≤ 8 °C")
    parser.add_argument("--days", type=int, required=True, help="продолжительность того же периода, сут/год")
    args = parser.parse_args()
    try:
        gsop = heating_degree_days(**vars(args))
        resistance = residential_wall_base_resistance(gsop)
    except ValueError as exc:
        parser.error(str(exc))
    source = json.loads(files("sp_calc").joinpath("source.json").read_text(encoding="utf-8"))
    report = {
        "inputs": vars(args),
        "heating_degree_days_C_day_per_year": gsop,
        "base_wall_resistance_m2_C_per_W": resistance,
        "source": source,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
