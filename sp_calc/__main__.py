import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from .building import building_thermal_characteristic, building_thermal_requirement
from .dormitory import (
    dormitory_inlet_load,
    dormitory_lighting_load,
    dormitory_socket_load,
    dormitory_stove_load,
)
from .electrical import air_conditioning_load, apartment_load, comfort_apartment_load, residential_building_load
from .enclosures import gate_resistance, residential_glazing_mean_check, surface_temperature_check
from .ground import (
    annual_ground_heat_loss,
    buried_wall_resistance,
    ground_floor_resistance,
    rectangular_floor_zones,
    uniform_buried_wall_zones,
)
from .public_buildings import (
    public_cleaning_load,
    public_combined_load,
    public_complex_power_load,
    public_dishwasher_load,
    public_hall_load,
    public_inlet_load,
    public_kitchen_load,
    public_lighting_load,
    public_power_factor,
    public_power_load,
    public_socket_load,
)
from .requirements import DROP_ELEMENTS, INSIDE_SURFACES, gate_requirement, special_element_requirement
from .thermal import (
    ENVELOPE_ELEMENTS,
    envelope_requirement,
    heating_degree_days,
    residential_wall_base_resistance,
    residential_wall_requirement,
    temperature_factor,
)
from .wall import _compare_resistance, compare_residential_wall, wall_resistance


def special_requirement_cli(argv, source):
    parser = argparse.ArgumentParser(prog="python -m sp_calc special-requirement")
    commands = parser.add_subparsers(dest="case", required=True)
    gate = commands.add_parser("gate", help="ворота по таблице 8")
    gate.add_argument("--gsop", type=float, required=True, help="ГСОП помещения с воротами")
    gate.add_argument("--area-m2", type=float, required=True)
    for case in ("reconstruction", "opaque_entrance_door", "partition", "high_heat_industrial"):
        command = commands.add_parser(case)
        command.add_argument("--row", type=int, choices=range(1, 6), required=True, help="позиция таблицы 5")
        command.add_argument("--indoor-c", type=float, required=True)
        command.add_argument("--cold-side-c", type=float, required=True)
        command.add_argument("--element", choices=DROP_ELEMENTS, default="wall")
        command.add_argument("--surface", choices=INSIDE_SURFACES)
        command.add_argument("--dew-point-c", type=float)
        if case == "high_heat_industrial":
            command.add_argument("--sensible-surplus-w-m3", type=float, required=True)
            command.add_argument("--relative-humidity-pct", type=float, required=True)
    args = vars(parser.parse_args(argv))
    try:
        if args["case"] == "gate":
            result = {"case": "gate", "required_m2k_w": gate_requirement(gsop=args["gsop"], area_m2=args["area_m2"])}
        else:
            result = special_element_requirement(**args)
        print(json.dumps({"inputs": args, "requirement": result, "source": source},
                         indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, ArithmeticError) as exc:
        parser.error(str(exc))


def building_cli(argv, source):
    parser = argparse.ArgumentParser(prog="python -m sp_calc building")
    commands = parser.add_subparsers(dest="action", required=True)
    requirement = commands.add_parser("requirement", help="норматив по таблице 7")
    requirement.add_argument("--heated-volume-m3", type=float, required=True)
    requirement.add_argument("--gsop", type=float, required=True)
    calculate = commands.add_parser("calculate", help="расчёт оболочки по приложению Д")
    calculate.add_argument("input", type=Path, help="JSON с отапливаемым объёмом и оболочкой здания")
    args = parser.parse_args(argv)
    try:
        if args.action == "requirement":
            data = dict(heated_volume_m3=args.heated_volume_m3, gsop=args.gsop)
            result = {**data, **building_thermal_requirement(**data)}
        else:
            data = json.loads(args.input.read_text(encoding="utf-8"))
            result = building_thermal_characteristic(**data)
        print(json.dumps({"result": result, "source": source}, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, TypeError, ArithmeticError, OSError) as exc:
        parser.error(str(exc))


def enclosure_cli(argv, source):
    routes = {
        "ground-floor": ground_floor_resistance,
        "buried-wall": buried_wall_resistance,
        "annual-ground-loss": annual_ground_heat_loss,
        "gate": gate_resistance,
        "surface": surface_temperature_check,
        "glazing-mean": residential_glazing_mean_check,
    }
    parser = argparse.ArgumentParser(prog="python -m sp_calc enclosure")
    parser.add_argument("case", choices=routes)
    parser.add_argument("input", type=Path, help="JSON с исходными данными")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        if args.case == "ground-floor" and "rectangle" in data:
            geometry = rectangular_floor_zones(**data.pop("rectangle"))
            data = dict(**data, **geometry)
        if args.case == "buried-wall" and "uniform_wall" in data:
            geometry = uniform_buried_wall_zones(**data.pop("uniform_wall"))
            data = dict(**data, **geometry)
        result = routes[args.case](**data)
        print(json.dumps({"result": result, "source": source}, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, TypeError, ArithmeticError, OSError) as exc:
        parser.error(str(exc))


def electrical_cli(argv):
    routes = {
        "residential": residential_building_load,
        "apartments": apartment_load,
        "comfort": comfort_apartment_load,
        "air-conditioning": air_conditioning_load,
        "dormitory": dormitory_inlet_load,
        "dormitory-lighting": dormitory_lighting_load,
        "dormitory-sockets": dormitory_socket_load,
        "dormitory-stoves": dormitory_stove_load,
        "public-building": public_inlet_load,
        "public-lighting": public_lighting_load,
        "public-sockets": public_socket_load,
        "public-power": public_power_load,
        "public-kitchen": public_kitchen_load,
        "public-dishwashers": public_dishwasher_load,
        "public-combined": public_combined_load,
        "public-hall": public_hall_load,
        "public-cleaning": public_cleaning_load,
        "public-complex": public_complex_power_load,
        "public-power-factor": public_power_factor,
    }
    parser = argparse.ArgumentParser(prog="python -m sp_calc electrical", description="Нагрузки по СП 256")
    parser.add_argument("case", choices=routes)
    parser.add_argument("input", type=Path, help="JSON с исходными данными")
    args = parser.parse_args(argv)
    try:
        source = json.loads(files("sp_calc").joinpath("sp256-source.json").read_text(encoding="utf-8"))
        data = json.loads(args.input.read_text(encoding="utf-8"))
        result = routes[args.case](**data)
        print(json.dumps({"result": result, "source": source}, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError) as exc:
        parser.error(str(exc))


def main():
    if sys.argv[1:2] == ["electrical"]:
        return electrical_cli(sys.argv[2:])

    source = json.loads(files("sp_calc").joinpath("source.json").read_text(encoding="utf-8"))
    if sys.argv[1:2] == ["norm-check"]:
        from .verification import norm_check
        return norm_check(sys.argv[2:], source)

    if sys.argv[1:2] == ["enclosure"]:
        return enclosure_cli(sys.argv[2:], source)

    if sys.argv[1:2] == ["building"]:
        return building_cli(sys.argv[2:], source)

    if sys.argv[1:2] == ["special-requirement"]:
        return special_requirement_cli(sys.argv[2:], source)

    parser = argparse.ArgumentParser(description="Требуемое сопротивление ограждения по СП 50",
                                     epilog="СП 256: python -m sp_calc electrical --help. "
                                            "Проверка оснований: python -m sp_calc norm-check --help")
    parser.add_argument("--indoor-c", type=float, required=True, help="расчётная температура внутри, °C")
    parser.add_argument("--period-mean-c", type=float, required=True, help="средняя температура отопительного периода, °C")
    parser.add_argument("--days", type=int, required=True, help="продолжительность того же периода, сут/год")
    parser.add_argument("--period-limit-c", type=int, choices=(8, 10), help="порог отопительного периода, по умолчанию 8 °C")
    parser.add_argument("--category", choices=("1.1", "1.2", "2", "3"), help="категория по таблице 3")
    parser.add_argument("--element", choices=ENVELOPE_ELEMENTS, help="тип ограждения по таблице 3")
    parser.add_argument("--wall", type=Path, help="JSON с участками стены и узлами")
    parser.add_argument("--fragment-warm-side-c", type=float, help="средняя температура тёплой стороны фрагмента, °C")
    parser.add_argument("--fragment-cold-side-c", type=float, help="средняя температура холодной стороны фрагмента, °C")
    args = parser.parse_args()
    climate = dict(indoor_c=args.indoor_c, period_mean_c=args.period_mean_c, days=args.days)
    if args.period_limit_c is not None:
        climate["period_limit_c"] = args.period_limit_c
    general = args.category is not None or args.element is not None
    if args.wall is not None and args.element not in (None, "wall"):
        parser.error("--wall поддерживает фактическое сопротивление наружной стены")
    try:
        gsop = heating_degree_days(**climate)
        report = {"inputs": climate, "heating_degree_days_C_day_per_year": gsop, "source": source}
        if not general:
            report["base_wall_resistance_m2_C_per_W"] = residential_wall_base_resistance(gsop)
        nt = 1.0
        if args.fragment_warm_side_c is not None or args.fragment_cold_side_c is not None:
            fragment = dict(fragment_warm_side_c=args.fragment_warm_side_c,
                            fragment_cold_side_c=args.fragment_cold_side_c)
            nt = temperature_factor(indoor_c=args.indoor_c, period_mean_c=args.period_mean_c, **fragment)
            report["inputs"].update({key: value for key, value in fragment.items() if value is not None})
            if args.wall is None and not general:
                report["requirement"] = residential_wall_requirement(gsop=gsop, nt=nt)
        if general:
            selection = dict(category=args.category or "1.1", element=args.element or "wall")
            report["inputs"].update(selection)
            report["requirement"] = envelope_requirement(gsop=gsop, nt=nt, **selection)
        if args.wall is not None:
            wall_input = json.loads(args.wall.read_text(encoding="utf-8"))
            wall = wall_resistance(**wall_input)
            report["inputs"]["wall"] = wall_input
            report["wall"] = wall
            actual = wall["r_reduced_m2k_w"]
            if general:
                report["comparison"] = _compare_resistance(r_reduced_m2k_w=actual, requirement=report["requirement"])
            else:
                report["comparison"] = compare_residential_wall(gsop=gsop, r_reduced_m2k_w=actual, nt=nt)
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, TypeError, ArithmeticError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
