"""Активные электрические нагрузки по СП 256.1325800.2016, изм. № 9."""

from bisect import bisect_left
from math import fsum, isfinite


_APARTMENT_COUNTS = (5, 6, 9, 12, 15, 18, 24, 40, 60, 100, 200, 400, 600, 1000)
_APARTMENT_TABLES = {
    "general": ("7.1", {
        "natural_gas": (4.5, 2.8, 2.3, 2, 1.8, 1.65, 1.4, 1.2, 1.05, .85, .77, .71, .69, .67),
        "lpg_or_solid": (6, 3.4, 2.9, 2.5, 2.2, 2, 1.8, 1.4, 1.3, 1.08, 1, .92, .84, .76),
        "electric": (10, 5.1, 3.8, 3.2, 2.8, 2.6, 2.2, 1.95, 1.7, 1.5, 1.36, 1.27, 1.23, 1.19),
    }),
    "moscow": ("7.1а", {
        "natural_gas": (4.5, 2.27, 1.86, 1.62, 1.46, 1.34, 1.13, .97, .85, .69, .62, .58, .56, .54, .53, .52),
        "electric": (10, 4.13, 3.08, 2.6, 2.27, 2.11, 1.78, 1.45, 1.16, .97, .91, .79, .67, .63, .61, .59),
    }),
    "saint_petersburg": ("7.1а.1", {
        "natural_gas": (4.5, 2.5, 2, 1.82, 1.63, 1.5, 1.27, 1, .95, .77, .7, .64, .62, .6, .59, .58),
        "electric": (10, 4.2, 3.15, 2.65, 2.32, 2.15, 1.83, 1.58, 1.38, 1.22, 1.1, 1.02, .99, .96, .95, .94),
    }),
}
_COMFORT_POWERS = (14, 20, 30, 40, 50, 60, 70)
_COMFORT_DEMAND = (.8, .65, .6, .55, .5, .48, .45)
_COMFORT_SIMULTANEITY = (1, .51, .38, .32, .29, .26, .24, .2, .18, .16, .14, .13, .11)

_LIFT_COUNTS = (2, 3, 4, 5, 6, 10, 20, 25)
_LIFT_DEMAND = (
    (.8, .8, .7, .7, .65, .5, .4, .35),
    (.9, .9, .8, .8, .75, .6, .5, .4),
)
_MOTOR_COUNTS = (2, 3, 5, 8, 10, 15, 20, 30, 50, 100, 200)
_MOTOR_DEMAND = (
    (1, .9, .8, .75, .7, .65, .65, .6, .55, .55, .5),
    (None, None, .75, .7, .65, .6, .6, .6, .55, .55, .5),
    (None, None, .7, .65, .65, .6, .6, .55, .5, .5, .45),
    (None, None, .65, .6, .6, .55, .5, .5, .5, .45, .45),
    (None, None, .6, .6, .55, .5, .5, .5, .45, .45, .4),
)
_LARGE_MOTOR_DEMAND = (.8, .75, .7) + _MOTOR_DEMAND[0][3:]


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
        raise ValueError(f"{name}: ожидается конечное неотрицательное число")
    return value


def _count(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name}: ожидается положительное целое число")
    return value


def _factor(value, name):
    if not 0 < _number(value, name) <= 1:
        raise ValueError(f"{name}: ожидается коэффициент в диапазоне (0; 1]")
    return value


def _lookup(x, nodes, values, table, *, interpolate):
    i = bisect_left(nodes, x)
    if i < len(nodes) and x == nodes[i] and values[i] is not None:
        return values[i]
    if interpolate and 0 < i < len(nodes) and x != nodes[i]:
        lower, upper = values[i - 1], values[i]
        if lower is not None and upper is not None:
            fraction = (x - nodes[i - 1]) / (nodes[i] - nodes[i - 1])
            return lower + (upper - lower) * fraction
    raise ValueError(f"таблица {table}: нет расчётного коэффициента для {x}")


def _documented_basis(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}: укажите основание проектного значения")
    return value


def _coefficient_with_project_value(tabulated, factor, basis, *, name, clause, gap):
    if tabulated is None:
        if factor is None:
            raise ValueError(f"п. {clause}: {gap}. Укажите {name} и project_basis")
        return _factor(factor, name), _documented_basis(basis, "project_basis")
    if factor is not None or basis is not None:
        raise ValueError(f"п. {clause}: проектное значение предусмотрено только вне заданного диапазона")
    return tabulated, clause


def power_group(*, installed_kw, demand_factor, utilization_factor=1, noncoincidence_factor=1):
    """Формула (2а) для группы однотипных работающих приёмников."""
    total = (_number(installed_kw, "installed_kw") * _factor(demand_factor, "demand_factor")
             * _factor(utilization_factor, "utilization_factor")
             * _factor(noncoincidence_factor, "noncoincidence_factor"))
    return {
        "clause": "7.1.2а", "formula": "(2а)", "installed_kw": installed_kw,
        "demand_factor": demand_factor, "utilization_factor": utilization_factor,
        "noncoincidence_factor": noncoincidence_factor, "calculated_kw": total,
    }


def apartment_load(*, count, stove, table="general", additional_groups=(),
                   phase_imbalance_percent=None):
    """Формула (1) для квартир одного табличного типа на рассматриваемой линии."""
    _count(count, "count")
    if phase_imbalance_percent is not None and _number(phase_imbalance_percent, "phase_imbalance_percent") > 15:
        raise ValueError("п. 7.1.2: неравномерность по фазам превышает 15 %")
    if table not in _APARTMENT_TABLES:
        raise ValueError("table: используйте general, moscow или saint_petersburg")
    table_number, rows = _APARTMENT_TABLES[table]
    if stove not in rows:
        raise ValueError(f"stove: тип плиты отсутствует в таблице {table_number}")
    if table == "general":
        nodes = _APARTMENT_COUNTS
        lookup_count = max(5, count)
    else:
        nodes = _APARTMENT_COUNTS + (1500, 2000)
        lookup_count = min(max(5, count), 2000)
    specific = _lookup(lookup_count, nodes, rows[stove], table_number, interpolate=True)
    groups = [power_group(**group) for group in additional_groups]
    base = specific * count
    additional_kw = fsum(group["calculated_kw"] for group in groups)
    return {
        "clause": "7.1.2", "formula": "(1)", "table": table_number, "count": count, "stove": stove,
        "phase_imbalance_percent": phase_imbalance_percent,
        "specific_kw_per_apartment": specific, "base_kw": base,
        "includes_common_lighting": True, "additional_groups": groups,
        "additional_kw": additional_kw, "additional_maximum_factor": .9,
        "calculated_kw": base + .9 * additional_kw,
    }


def comfort_apartment_load(*, count, declared_kw_per_apartment, main_heating_kw=0,
                           water_heating_kw=0, supplemental_floor_heating_kw=0,
                           minimum_kw=10, demand_factor=None, simultaneity_factor=None):
    """Формула (2) для однотипных квартир повышенной комфортности с электроплитами."""
    _count(count, "count")
    declared = _number(declared_kw_per_apartment, "declared_kw_per_apartment")
    ks = (_lookup(min(max(declared, 14), 70), _COMFORT_POWERS, _COMFORT_DEMAND, "7.2", interpolate=False)
          if demand_factor is None else _factor(demand_factor, "demand_factor"))
    ko = (_lookup(min(max(count, 5), 600), _APARTMENT_COUNTS[:13], _COMFORT_SIMULTANEITY, "7.3",
                  interpolate=False)
          if simultaneity_factor is None else _factor(simultaneity_factor, "simultaneity_factor"))
    per_apartment = max(declared * ks, _number(minimum_kw, "minimum_kw"))
    heat = _number(main_heating_kw, "main_heating_kw")
    water_and_floor = fsum((_number(water_heating_kw, "water_heating_kw"),
                           _number(supplemental_floor_heating_kw, "supplemental_floor_heating_kw")))
    base_kw = per_apartment * count * ko
    return {
        "clause": "7.1.2, 12.5", "formula": "(2)", "count": count, "stove": "electric",
        "declared_kw_per_apartment": declared, "minimum_kw_per_apartment": minimum_kw,
        "calculated_kw_per_apartment": per_apartment, "includes_common_lighting": False,
        "demand_factor": ks, "demand_basis": "7.2" if demand_factor is None else "project",
        "simultaneity_factor": ko, "simultaneity_basis": "7.3" if simultaneity_factor is None else "project",
        "base_kw": base_kw, "main_heating_kw": heat, "main_heating_factor": 1,
        "water_heating_kw": water_heating_kw, "supplemental_floor_heating_kw": supplemental_floor_heating_kw,
        "water_and_floor_factor": .7, "calculated_kw": base_kw + heat + .7 * water_and_floor,
    }


def lift_load(*, motor_powers_kw, floors):
    """Формула (5) и таблица 7.4 для лифтов одной категории этажности."""
    _count(floors, "floors")
    powers = [_number(power, "motor_powers_kw") for power in motor_powers_kw]
    if not powers or min(powers) == 0:
        raise ValueError("motor_powers_kw: задайте положительные паспортные мощности лифтов")
    count = len(powers)
    # Один лифт за пределами таблицы. Для одиночной нагрузки используем его полную мощность.
    demand = 1 if count == 1 else _lookup(
        min(count, 25), _LIFT_COUNTS, _LIFT_DEMAND[floors >= 12], "7.4", interpolate=True)
    installed = fsum(powers)
    return {
        "clause": "7.1.7", "formula": "(5)", "count": count, "floors": floors,
        "installed_kw": installed, "demand_factor": demand,
        "demand_basis": "single_lift_full_power" if count == 1 else "7.4",
        "calculated_kw": installed * demand,
    }


def equipment_demand_factor(*, count, table_row, large_motors=False):
    """Таблица 7.5. Строку выбирают по доле оборудования в общей силовой мощности."""
    _count(count, "count")
    _count(table_row, "table_row")
    if table_row > len(_MOTOR_DEMAND):
        raise ValueError("table_row: ожидается строка 1–5 таблицы 7.5")
    if not isinstance(large_motors, bool):
        raise ValueError("large_motors: ожидается логическое значение")
    values = _LARGE_MOTOR_DEMAND if large_motors and table_row == 1 else _MOTOR_DEMAND[table_row - 1]
    return _lookup(count, _MOTOR_COUNTS, values, "7.5", interpolate=True)


def air_conditioning_room_share(*, settlement_group, climate_subdistrict):
    """Таблица 7.1б. Код подрайона в виде римского числа и русской буквы."""
    group = _count(settlement_group, "settlement_group")
    if group not in (1, 2):
        raise ValueError("settlement_group: ожидается 1 или 2 по таблице 7.1б")
    climates = (("IА", "IВ", "IД"), ("IIБ", "IIВ", "IIГ"), ("IIIА", "IIIБ", "IIIВ"),
                ("IVА", "IVБ", "IVВ", "IVГ"))
    shares = ((.35, .60, .80, 1), (.25, .45, .60, .75))
    if climate_subdistrict in ("IБ", "IГ", "IIА"):
        raise ValueError("таблица 7.1б: доля принимается по заданию на проектирование")
    for climates_column, share in zip(climates, shares[group - 1]):
        if climate_subdistrict in climates_column:
            return share
    raise ValueError("climate_subdistrict: неизвестный климатический подрайон")


def air_conditioning_load(*, conditioned_rooms, mean_room_area_m2, installed_kw=None):
    """Силовая нагрузка кондиционирования для летнего максимума по 7.1.2."""
    _count(conditioned_rooms, "conditioned_rooms")
    area = _number(mean_room_area_m2, "mean_room_area_m2")
    if area == 0:
        raise ValueError("mean_room_area_m2: площадь должна быть больше нуля")
    used_default = installed_kw is None
    if used_default:
        installed_kw = .9 * conditioned_rooms
    demand = equipment_demand_factor(count=conditioned_rooms, table_row=1)
    utilization = _lookup(min(max(area, 16), 25), (16, 25), (.7, 1), "7.1.2", interpolate=True)
    group = power_group(installed_kw=installed_kw, demand_factor=demand, utilization_factor=utilization)
    return {
        **group, "clause": "7.1.2, 7.1.2а", "demand_basis": "7.5, строка 1",
        "period": "summer", "conditioned_rooms": conditioned_rooms,
        "mean_room_area_m2": area, "used_default_0_9_kw_per_room": used_default,
    }


def _residential_correction(apartments, region_group, correction_kw_factor, correction_basis):
    applicable = apartments.get("table") == "7.1" and apartments["count"] >= 6
    if not applicable:
        if region_group is not None or correction_kw_factor is not None or correction_basis is not None:
            raise ValueError("п. 7.1.10: поправка применяется к расчётам по 7.1 от 6 квартир")
        return 1, "7.1.10"
    if region_group is not None and _count(region_group, "region_group") > 8:
        raise ValueError("region_group: ожидается группа 1–8 таблицы 7.5а")
    if correction_kw_factor is not None:
        factor = _number(correction_kw_factor, "correction_kw_factor")
        if not factor or not isinstance(correction_basis, str) or not correction_basis.strip():
            raise ValueError("для проектной поправки нужны положительный коэффициент и основание")
        return factor, correction_basis
    if correction_basis is not None:
        raise ValueError("correction_basis применяется вместе с correction_kw_factor")
    values = {1: .81, 2: .91}
    if region_group not in values:
        raise ValueError("таблица 7.5а: укажите группу 1–2 или документированный проектный коэффициент")
    return values[region_group], "7.5а"


def _fire_supply_line(fire_receivers_kw):
    if fire_receivers_kw is None:
        return None
    fire_kw = fsum(_number(power, "fire_receivers_kw") for power in fire_receivers_kw)
    return {"clause": "7.1.9", "demand_factor": 1, "calculated_kw": fire_kw}


def residential_building_load(*, apartments=None, comfort_apartments=None, lifts=None,
                              common_motor_groups=(), other_common_groups=(), common_lighting_kw=0,
                              fire_receivers_kw=None, region_group=None, correction_kw_factor=None,
                              correction_basis=None):
    """Формула (6) на вводе/шинах, отдельная нагрузка противопожарной линии по 7.1.9."""
    if (apartments is None) == (comfort_apartments is None):
        raise ValueError("задайте либо apartments, либо comfort_apartments")
    dwelling = (apartment_load(**apartments) if apartments is not None
                else comfort_apartment_load(**comfort_apartments))
    correction, basis = _residential_correction(dwelling, region_group, correction_kw_factor, correction_basis)

    lift = None if lifts is None else lift_load(**lifts)
    motors = []
    for group in common_motor_groups:
        installed = _number(group["installed_kw"], "installed_kw")
        selection = {key: value for key, value in group.items() if key != "installed_kw"}
        demand = equipment_demand_factor(**selection)
        motors.append({
            **selection, "basis": "7.1.8, таблица 7.5", "installed_kw": installed,
            "demand_factor": demand, "calculated_kw": installed * demand,
        })
    other = [power_group(**group) for group in other_common_groups]
    common_kw = fsum(group["calculated_kw"] for group in motors + other)
    if lift is not None:
        common_kw += lift["calculated_kw"]

    lighting_kw = _number(common_lighting_kw, "common_lighting_kw")
    lighting_added_kw = 0 if dwelling["includes_common_lighting"] else lighting_kw
    corrected_kw = correction * dwelling["calculated_kw"]
    return {
        "clause": "7.1.10", "formula": "(6)", "apartments": dwelling,
        "regional_group": region_group, "correction_factor": correction, "correction_basis": basis,
        "corrected_apartments_kw": corrected_kw, "lifts": lift, "common_motor_groups": motors,
        "other_common_groups": other, "common_power_kw": common_kw, "common_power_maximum_factor": .9,
        "common_lighting": {"clause": "7.1.1", "group_demand_factor": 1, "group_kw": lighting_kw,
                            "added_to_feeder_kw": lighting_added_kw},
        "calculated_kw": corrected_kw + .9 * common_kw + lighting_added_kw,
        "fire_supply_line": _fire_supply_line(fire_receivers_kw),
    }
