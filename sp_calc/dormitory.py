"""Электрические нагрузки общежитий коридорного типа по СП 256."""

from bisect import bisect_left
from math import fsum

from .electrical import _count, _factor, _lookup, _number


_LIGHTING_LIMITS_KW = (5, 10, 15, 25, 50, 100, 200)
_LIGHTING_DEMAND = (1, .9, .85, .8, .7, .65, .6, .55)
_SOCKET_LIMITS = (10, 20, 50, 100, 200, 400, 600)
_SOCKET_SIMULTANEITY = (1, .9, .8, .7, .6, .5, .4)
_STOVE_COUNTS = (1, 2, 20, 100, 200)
_STOVE_DEMAND = (1, .9, .4, .2, .15)
_BURNER_FACTORS = {2: .5, 3: .75, 4: 1}


def _documented_basis(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}: укажите основание проектного значения")
    return value


def _demand_with_project_value(tabulated, factor, basis, *, name, clause, gap):
    if tabulated is None:
        if factor is None:
            raise ValueError(f"п. {clause}: {gap}. Укажите {name} и project_basis")
        return _factor(factor, name), _documented_basis(basis, "project_basis")
    if factor is not None or basis is not None:
        raise ValueError(f"п. {clause}: проектное значение предусмотрено только вне заданного диапазона")
    return tabulated, clause


def dormitory_lighting_load(*, installed_kw, circuit="feeder"):
    """Общее освещение по 7.1.3 или групповая сеть жилых помещений по 7.1.1."""
    installed = _number(installed_kw, "installed_kw")
    if circuit == "feeder":
        clause = "7.1.3"
        demand = _LIGHTING_DEMAND[bisect_left(_LIGHTING_LIMITS_KW, installed)]
    elif circuit == "room_group":
        clause, demand = "7.1.1", 1
    else:
        raise ValueError("circuit: используйте feeder или room_group")
    return {
        "clause": clause, "circuit": circuit, "installed_kw": installed,
        "demand_factor": demand, "calculated_kw": installed * demand,
    }


def dormitory_socket_load(*, count, project_simultaneity_factor=None, project_basis=None):
    """Формула (3) по 7.1.4 для розеточной групповой или питающей линии."""
    _count(count, "count")
    specific = .1 if count <= 100 else .06
    if count <= 600:
        tabulated = _SOCKET_SIMULTANEITY[bisect_left(_SOCKET_LIMITS, count)]
    else:
        tabulated = .35 if count > 650 else None

    factor, basis = _demand_with_project_value(
        tabulated, project_simultaneity_factor, project_basis,
        name="project_simultaneity_factor", clause="7.1.4",
        gap="для 601–650 розеток коэффициент одновременности не задан",
    )
    return {
        "clause": "7.1.4", "formula": "(3)", "count": count, "specific_kw_per_socket": specific,
        "simultaneity_factor": factor, "simultaneity_basis": basis,
        "calculated_kw": specific * count * factor,
    }


def dormitory_stove_load(*, groups, project_demand_factor=None, project_basis=None):
    """Формула (4) по 7.1.5 для бытовых напольных электроплит."""
    installed_groups = []
    for group in groups:
        count = _count(group["count"], "count")
        burners = _count(group["burners"], "burners")
        if burners not in _BURNER_FACTORS:
            raise ValueError("burners: ожидается 2, 3 или 4 конфорки")
        unit_kw = _number(group["unit_kw"], "unit_kw")
        if unit_kw == 0:
            raise ValueError("unit_kw: установленная мощность плиты должна быть больше нуля")
        installed_groups.append({
            "count": count, "burners": burners, "unit_kw": unit_kw,
            "burner_factor": _BURNER_FACTORS[burners],
            "installed_kw": unit_kw * count, "equivalent_count": count * _BURNER_FACTORS[burners],
        })
    if not installed_groups:
        raise ValueError("groups: задайте хотя бы одну группу электроплит")

    count = sum(group["count"] for group in installed_groups)
    equivalent = fsum(group["equivalent_count"] for group in installed_groups)
    installed = fsum(group["installed_kw"] for group in installed_groups)
    tabulated = None
    if equivalent <= 200:
        tabulated = _lookup(max(1, equivalent), _STOVE_COUNTS, _STOVE_DEMAND, "7.1.5", interpolate=True)
    demand, basis = _demand_with_project_value(
        tabulated, project_demand_factor, project_basis,
        name="project_demand_factor", clause="7.1.5",
        gap="приведённое число плит превышает 200, последнюю точку интерполяции",
    )
    if equivalent < 1:
        basis = "Полная установленная мощность одиночной плиты"
    return {
        "clause": "7.1.5", "formula": "(4)", "groups": installed_groups, "count": count,
        "equivalent_count": equivalent, "installed_kw": installed, "demand_factor": demand,
        "demand_basis": basis, "calculated_kw": installed * demand,
    }


def dormitory_inlet_load(*, general_lighting_installed_kw=0, common_lighting=None,
                        sockets=None, stoves=None, public_premises_load_kw=0):
    """Ввод или шины РУ-0,4 кВ при смешанном питании по 7.1.6."""
    lighting = dormitory_lighting_load(installed_kw=general_lighting_installed_kw)
    common_lighting_report = None
    lighting_kw = lighting["calculated_kw"]
    if common_lighting is not None:
        common_kw = _number(common_lighting["calculated_kw"], "common_lighting.calculated_kw")
        basis = _documented_basis(common_lighting.get("basis"), "common_lighting.basis")
        common_lighting_report = {"calculated_kw": common_kw, "basis": basis}
        lighting_kw += common_kw
    sockets_report = None if sockets is None else dormitory_socket_load(**sockets)
    stoves_report = None if stoves is None else dormitory_stove_load(**stoves)
    loads = (
        lighting_kw,
        sockets_report["calculated_kw"] if sockets_report else 0,
        stoves_report["calculated_kw"] if stoves_report else 0,
        _number(public_premises_load_kw, "public_premises_load_kw"),
    )
    if sum(value > 0 for value in loads) < 2:
        raise ValueError("п. 7.1.6: для смешанного питания нужны нагрузки как минимум двух видов")
    subtotal = fsum(loads)
    return {
        "clause": "7.1.6", "general_lighting": lighting, "common_lighting": common_lighting_report,
        "lighting_kw": lighting_kw, "sockets": sockets_report, "stoves": stoves_report,
        "public_premises_load_kw": public_premises_load_kw, "feeder_sum_kw": subtotal,
        "mixed_supply_factor": .75, "calculated_kw": subtotal * .75,
    }
