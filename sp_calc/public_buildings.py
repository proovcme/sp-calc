"""Активные электрические нагрузки общественных зданий по СП 256."""

from bisect import bisect_left
from math import fsum

from .electrical import (
    _coefficient_with_project_value, _count, _documented_basis, _factor, _fire_supply_line, _lookup, _number,
    equipment_demand_factor, lift_load,
)


_LIGHTING_NODES = (5, 10, 15, 25, 50, 100, 200, 400, 500)
_LIGHTING_DEMAND = (
    (1, .8, .7, .6, .5, .4, .35, .3, .3),
    (1, .9, .85, .8, .75, .7, .65, .6, .5),
    (1, .95, .9, .85, .8, .75, .7, .65, .6),
    (1, 1, .95, .9, .85, .8, .75, .7, .65),
    (1, 1, 1, 1, 1, 1, None, None, None),
    (1, .9, .8, .75, .7, .65, .55, None, None),
    (1, .9, .8, .7, .65, .6, .5, None, None),
)
_FIXED_LIGHTING = {
    "working_group": ("7.2.2", 1), "emergency": ("7.2.2", 1),
    "evacuation": ("7.2.2", 1), "display": ("7.2.2", 1), "advertising": ("7.2.2", 1),
    "stage_adjustable": ("7.2.3", .35), "stage_fixed": ("7.2.3", .2),
}
_SOCKET_DEMAND = ({"group": 1, "feeder": .2, "inlet": .1},
                  {"group": 1, "feeder": .4, "inlet": .2})
_POWER_DEMAND = {
    8: (.5, .2), 9: (.5, .4), 11: (.5, .2), 12: (.5, .2), 13: (.4, .15),
    14: (.5, .2), 15: (.6, .3), 16: (.7, .5), 17: (.4, .15),
}
_KITCHEN_COUNTS = (1, 2, 3, 5, 8, 10, 15, 20, 30, 60, 100, 120)
_KITCHEN_DEMAND = (1, .9, .85, .75, .65, .6, .5, .45, .4, .3, .3, .25)
_DISHWASHER_DEMAND = {"cold": (1, .9, .85), "hot": (.65, .6, .55)}
_COMBINED_DEMAND = ((.9, .85, .9), (.95, .9, .95), (.85, .8, .85), (.85, .75, .85), (.95, .9, .95))
_COMBINED_AC_DEMAND = {1: (.85, .75, .85), 5: (.85, .75, .85)}
_COOLING_RATIO = (15, 20, 50, 100, 150)
_COOLING_DEMAND = (1, .8, .6, .4, .2)
_POWER_FACTORS = {
    "catering_electric": .98, "catering_partial": .95, "retail": .85,
    "nursery_with_kitchen": .98, "nursery_without_kitchen": .95,
    "school_with_kitchen": .95, "school_without_kitchen": .9,
    "dry_cleaning_laundry": .75, "vocational_classroom": .9, "vocational_workshop": .6,
    "hotel_without_restaurant": .85, "hotel_with_restaurant": .9,
    "office_design_finance": .85, "hairdresser_salon": .97, "atelier_services": .85,
    "lift": .65, "computer": .65, "fluorescent": .92, "incandescent": 1,
    "compensated_drl_dri": .85,
}


def _powers(values, name):
    powers = [_number(power, name) for power in values]
    if not powers or min(powers) == 0:
        raise ValueError(f"{name}: задайте положительные установленные мощности")
    return powers


def public_lighting_load(*, installed_kw, kind="working_feeder", table_row=None,
                         project_demand_factor=None, project_basis=None):
    """Пп. 7.2.1–7.2.3 и таблица 7.6."""
    installed = _number(installed_kw, "installed_kw")
    if kind == "working_feeder":
        if _count(table_row, "table_row") > len(_LIGHTING_DEMAND):
            raise ValueError("table_row: укажите строку 1–7 таблицы 7.6")
        row = _LIGHTING_DEMAND[table_row - 1]
        upper = max(node for node, value in zip(_LIGHTING_NODES, row) if value is not None)
        tabulated = None
        if installed <= upper or row[-1] is not None:
            tabulated = _lookup(min(max(installed, 5), 500), _LIGHTING_NODES, row, "7.6", interpolate=True)
        clause = "7.2.1"
        demand, basis = _coefficient_with_project_value(
            tabulated, project_demand_factor, project_basis, name="project_demand_factor",
            clause=clause, gap="за пределами заполненного ряда таблицы 7.6",
        )
        if basis == clause:
            basis = "7.6"
    else:
        if kind not in _FIXED_LIGHTING:
            raise ValueError("kind: неизвестный вид линии освещения")
        if table_row is not None or project_demand_factor is not None or project_basis is not None:
            raise ValueError("для этого вида освещения коэффициент задан непосредственно СП")
        clause, demand = _FIXED_LIGHTING[kind]
        basis = clause
    return {"clause": clause, "kind": kind, "table_row": table_row, "installed_kw": installed,
            "demand_factor": demand, "demand_basis": basis, "calculated_kw": installed * demand}


def public_socket_load(*, count, table_row, network):
    """Формула (7) для обычных розеточных сетей и вводов по таблице 7.7."""
    _count(count, "count")
    if _count(table_row, "table_row") > len(_SOCKET_DEMAND):
        raise ValueError("table_row: укажите строку 1 или 2 таблицы 7.7")
    row = _SOCKET_DEMAND[table_row - 1]
    if network not in row:
        raise ValueError("network: укажите group, feeder или inlet")
    demand = row[network]
    return {"clause": "7.2.4", "formula": "(7)", "table": "7.7", "table_row": table_row,
            "network": network, "count": count, "specific_kw_per_socket": .06,
            "demand_factor": demand, "calculated_kw": demand * .06 * count}


def public_light_and_socket_load(*, lighting_kw, sockets_kw):
    """Формула (8) по 7.2.5 для совместного питания освещения и розеток."""
    lighting = _number(lighting_kw, "lighting_kw")
    sockets = _number(sockets_kw, "sockets_kw")
    return {"clause": "7.2.5", "formula": "(8)", "lighting_kw": lighting, "sockets_kw": sockets,
            "calculated_kw": fsum((lighting, sockets))}


def _power_result(powers, demand):
    installed, largest = fsum(powers), max(powers)
    return {"count": len(powers), "installed_kw": installed, "largest_receiver_kw": largest,
            "demand_factor": demand, "calculated_kw": max(installed * demand, largest)}


def public_power_load(*, receiver_powers_kw, table_row, equipment_table_row=None, floors=None,
                      project_demand_factor=None, project_basis=None):
    """Формула (9) и таблица 7.8 для рабочей группы силовых приёмников."""
    powers = _powers(receiver_powers_kw, "receiver_powers_kw")
    count = len(powers)
    _count(table_row, "table_row")
    if table_row in (1, 3, 7):
        raise ValueError("таблица 7.8: для строк 1, 3 и 7 используйте расчёт пищеблока, посудомоечных машин или зала")
    if table_row not in (2, 4, 5, 6, 10) and table_row not in _POWER_DEMAND:
        raise ValueError("table_row: укажите строку таблицы 7.8")
    if table_row != 4 and equipment_table_row is not None:
        raise ValueError("equipment_table_row: нужен только для строки 4 таблицы 7.8")
    if table_row != 6 and floors is not None:
        raise ValueError("floors: нужен только для строки 6 таблицы 7.8")

    demand = None
    basis = "7.8"
    gap = "коэффициент для 4–5 приёмников в этой строке таблицы 7.8 не задан"
    if table_row == 6:
        demand = lift_load(motor_powers_kw=powers, floors=floors)["demand_factor"]
        basis = "7.4" if count > 1 else "7.8, примечание 2"
    elif count == 1:
        demand, basis = 1, "7.8, примечание 2"
    elif table_row in _POWER_DEMAND:
        if count <= 3 or count > 5:
            demand = _POWER_DEMAND[table_row][count > 5]
    else:
        row = equipment_table_row if table_row == 4 else 1
        if row is None:
            raise ValueError("equipment_table_row: укажите строку таблицы 7.5 по доле оборудования")
        _count(row, "equipment_table_row")
        if row > 5:
            raise ValueError("equipment_table_row: ожидается строка 1–5 таблицы 7.5")
        large = [power > 30 for power in powers]
        mixed_size = row == 1 and count < 8 and any(large) and not all(large)
        gap = "для этой группы требуется проектное основание коэффициента по таблице 7.5"
        if not mixed_size and (row == 1 or count >= 5) and count <= 200:
            demand = equipment_demand_factor(count=count, table_row=row, large_motors=all(large))
            basis = f"7.5, строка {row}"
    demand, chosen_basis = _coefficient_with_project_value(
        demand, project_demand_factor, project_basis, name="project_demand_factor", clause="7.2.7", gap=gap,
    )
    clause, formula = ("7.2.12, 7.1.7", "(5)") if table_row == 6 else ("7.2.6–7.2.7", "(9)")
    return {"clause": clause, "formula": formula, "table": "7.8", "table_row": table_row,
            "demand_basis": basis if chosen_basis == "7.2.7" else chosen_basis, **_power_result(powers, demand)}


def public_dishwasher_load(*, receiver_powers_kw, water_supply,
                           project_demand_factor=None, project_basis=None):
    """Таблица 7.10 для расчёта питающей линии по 7.2.8."""
    powers = _powers(receiver_powers_kw, "receiver_powers_kw")
    if water_supply not in _DISHWASHER_DEMAND:
        raise ValueError("water_supply: укажите cold или hot для машин одного типа")
    count = len(powers)
    tabulated = _DISHWASHER_DEMAND[water_supply][count - 1] if count <= 3 else None
    demand, basis = _coefficient_with_project_value(
        tabulated, project_demand_factor, project_basis, name="project_demand_factor", clause="7.2.8",
        gap="таблица 7.10 содержит коэффициенты для одной, двух или трёх машин",
    )
    installed = fsum(powers)
    return {"clause": "7.2.8", "table": "7.10", "water_supply": water_supply, "count": count,
            "installed_kw": installed, "demand_factor": demand,
            "demand_basis": "7.10" if basis == "7.2.8" else basis, "calculated_kw": installed * demand}


def public_kitchen_load(*, thermal_powers_kw, other_technology_powers_kw=(), dishwashers=None,
                        service_groups=(), institutional_inlet=False):
    """Формулы (10) и (11) для пищеблока."""
    if not isinstance(institutional_inlet, bool):
        raise ValueError("institutional_inlet: ожидается логическое значение")
    thermal = _powers(thermal_powers_kw, "thermal_powers_kw")
    other = list(other_technology_powers_kw)
    if other:
        other = _powers(other, "other_technology_powers_kw")
    demand = _lookup(min(len(thermal), 120), _KITCHEN_COUNTS, _KITCHEN_DEMAND, "7.9", interpolate=True)
    technology = _power_result(thermal + other, demand)
    technology["thermal_count"] = len(thermal)
    technology["table"] = "7.9"
    dishwasher_report = None if dishwashers is None else public_dishwasher_load(**dishwashers)
    dishwasher_kw = 0 if dishwasher_report is None else dishwasher_report["calculated_kw"]
    service = [public_power_load(table_row=5, **group) for group in service_groups]
    service_kw = fsum(group["calculated_kw"] for group in service)
    technology_kw = technology["calculated_kw"]
    inlet_factor = .7 if institutional_inlet else 1
    return {"clause": "7.2.8–7.2.9", "technology": technology, "dishwashers": dishwasher_report,
            "service_groups": service, "service_kw": service_kw,
            "technology_and_dishwasher_feeder": {
                "formula": "(10)", "technology_participation_factor": .65,
                "calculated_kw": max(technology_kw, dishwasher_kw + .65 * technology_kw),
            },
            "power_inlet": {
                "formula": "(11)", "service_participation_factor": .6, "institutional_factor": inlet_factor,
                "calculated_kw": inlet_factor * (technology_kw + .6 * service_kw),
            }}


def public_cleaning_load(*, three_phase):
    """П. 7.2.10 для распределительной линии уборочных механизмов."""
    if not isinstance(three_phase, bool):
        raise ValueError("three_phase: ожидается логическое значение")
    return {"clause": "7.2.10", "three_phase": three_phase, "unit_kw": 4.5 if three_phase else 2,
            "calculated_kw": 9 if three_phase else 4}


def public_hall_load(*, hall_lighting_kw=0, stage_lighting_kw=0, projectors_kw=(), audio_kw=0):
    """Пп. 7.2.13–7.2.14 для конференц-залов и актовых залов."""
    hall = _number(hall_lighting_kw, "hall_lighting_kw")
    stage = _number(stage_lighting_kw, "stage_lighting_kw")
    projector = max((_number(power, "projectors_kw") for power in projectors_kw), default=0)
    audio = _number(audio_kw, "audio_kw")
    cinema = projector + audio
    return {"clause": "7.2.13–7.2.14", "hall_lighting_kw": hall, "stage_lighting_kw": stage,
            "largest_projector_kw": projector, "audio_kw": audio, "cinema_kw": cinema,
            "calculated_kw": max(hall, stage, cinema)}


def public_complex_power_load(*, functional_groups_kw):
    """П. 7.2.15 для силовых вводов комплекса с разным назначением."""
    powers = _powers(functional_groups_kw, "functional_groups_kw")
    subtotal, largest = fsum(powers), max(powers)
    return {"clause": "7.2.15", "sum_kw": subtotal, "largest_group_kw": largest,
            "noncoincidence_factor": .85, "calculated_kw": max(.85 * subtotal, largest)}


def public_combined_load(*, lighting_and_sockets_kw, power_kw, table_row, cooling_kw=0, air_conditioned=None):
    """Формула (12) и таблица 7.11 для совместного питания."""
    lighting = _number(lighting_and_sockets_kw, "lighting_and_sockets_kw")
    power = _number(power_kw, "power_kw")
    cooling = _number(cooling_kw, "cooling_kw")
    if _count(table_row, "table_row") > len(_COMBINED_DEMAND):
        raise ValueError("table_row: укажите строку 1–5 таблицы 7.11")
    if air_conditioned is None:
        air_conditioned = cooling > 0
    if not isinstance(air_conditioned, bool) or (cooling > 0 and not air_conditioned):
        raise ValueError("air_conditioned: наличие нагрузки холодильных машин требует true")
    row = _COMBINED_DEMAND[table_row - 1]
    if air_conditioned:
        row = _COMBINED_AC_DEMAND.get(table_row, row)
    power_ratio = 100 * (lighting / power) if power else None
    noncoincidence = 1
    if power_ratio is not None and 20 <= power_ratio <= 250:
        noncoincidence = row[bisect_left((75, 140), power_ratio)]
    cooling_ratio = 100 * (lighting / cooling) if cooling else None
    cooling_factor = 1 if cooling_ratio is None else _lookup(
        min(max(cooling_ratio, 15), 150), _COOLING_RATIO, _COOLING_DEMAND, "7.11", interpolate=True,
    )
    return {"clause": "7.2.16", "formula": "(12)", "table": "7.11", "table_row": table_row,
            "air_conditioned": air_conditioned, "lighting_and_sockets_kw": lighting,
            "power_kw": power, "cooling_kw": cooling, "lighting_to_power_percent": power_ratio,
            "lighting_to_cooling_percent": cooling_ratio, "noncoincidence_factor": noncoincidence,
            "cooling_participation_factor": cooling_factor,
            "calculated_kw": noncoincidence * fsum((lighting, power, cooling_factor * cooling))}


def public_inlet_load(*, table_row, lighting_groups=(), socket_groups=(), power_groups=(), kitchen=None,
                      cooling_kw=0, air_conditioned=None, other_power_kw=0, education_dormitory_kw=0,
                      fire_receivers_kw=None):
    """Сбор нагрузок общественного здания на вводе по пп. 7.2.5, 7.2.16–7.2.17."""
    lights = [public_lighting_load(**group) for group in lighting_groups]
    sockets = [public_socket_load(network="inlet", **group) for group in socket_groups]
    power = [public_power_load(**group) for group in power_groups]
    kitchen_report = None if kitchen is None else public_kitchen_load(**kitchen)
    kitchen_kw = 0 if kitchen_report is None else kitchen_report["power_inlet"]["calculated_kw"]
    light_socket = public_light_and_socket_load(
        lighting_kw=fsum(group["calculated_kw"] for group in lights),
        sockets_kw=fsum(group["calculated_kw"] for group in sockets),
    )
    combined = public_combined_load(
        lighting_and_sockets_kw=light_socket["calculated_kw"],
        power_kw=fsum([group["calculated_kw"] for group in power]
                       + [kitchen_kw, _number(other_power_kw, "other_power_kw")]),
        table_row=table_row, cooling_kw=cooling_kw, air_conditioned=air_conditioned,
    )
    dormitory_kw = _number(education_dormitory_kw, "education_dormitory_kw")
    dormitory = {"clause": "7.2.17", "calculated_dormitory_kw": dormitory_kw,
                 "participation_factor": .2, "contribution_kw": .2 * dormitory_kw}
    return {"lighting_groups": lights, "socket_groups": sockets, "power_groups": power,
            "light_and_sockets": light_socket, "kitchen": kitchen_report, "other_power_kw": other_power_kw,
            "combined": combined, "education_dormitory": dormitory,
            "calculated_kw": combined["calculated_kw"] + dormitory["contribution_kw"],
            "fire_supply_line": _fire_supply_line(fire_receivers_kw)}


def public_power_factor(*, category, motor_unit_kw=None, project_value=None, project_basis=None):
    """Рекомендуемый коэффициент мощности по 7.2.18, таблица 7.12."""
    if category == "engineering_motor":
        unit = _number(motor_unit_kw, "motor_unit_kw")
        value = (.65, .75, .85)[bisect_left((1, 4), unit)]
    elif category == "fluorescent_uncompensated_single_up_to_30w":
        value = .5
    elif category in ("uncompensated_drl_dri", "gas_discharge_sign"):
        low, high = (.3, .5) if category == "uncompensated_drl_dri" else (.35, .4)
        value = _factor(project_value, "project_value")
        if not low <= value <= high:
            raise ValueError(f"project_value: ожидается значение от {low} до {high}")
        return {"clause": "7.2.18", "table": "7.12", "category": category, "power_factor": value,
                "basis": _documented_basis(project_basis, "project_basis")}
    elif category in _POWER_FACTORS:
        value = _POWER_FACTORS[category]
    else:
        raise ValueError("category: неизвестная категория таблицы 7.12")
    if (category != "engineering_motor" and motor_unit_kw is not None) or project_value is not None or project_basis is not None:
        raise ValueError("для этой категории лишние входные данные коэффициента мощности")
    return {"clause": "7.2.18", "table": "7.12", "category": category, "power_factor": value}
