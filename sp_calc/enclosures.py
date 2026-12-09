"""Закрытые ворота и санитарные требования по СП 50.13330.2024."""

from math import exp, fsum, log

from .requirements import gate_requirement
from .thermal import _check_numeric, _positive
from .wall import _compare_resistance, _elements, _line, _point

_GATE_JUNCTIONS = ("panel_joint", "head", "side", "sill")


def _gate_line(*, kind, length_m, psi_w_mk):
    if kind not in _GATE_JUNCTIONS:
        raise ValueError(f"Вид линейного узла должен быть одним из: {', '.join(_GATE_JUNCTIONS)}")
    return _line([], name=kind, length_m=length_m, psi_w_mk=psi_w_mk)


def _gate_hinge(*, count, chi_w_k):
    return _point([], name="hinge", count=count, chi_w_k=chi_w_k)


def gate_resistance(*, area_m2, r_conditional_m2k_w, linear_bridges, hinges, gsop=None):
    """Г.8 и (Г.1) для закрытых ворот. Rпр из глади, примыканий и петель."""
    area = _positive("area_m2", area_m2)
    plane = area / _positive("r_conditional_m2k_w", r_conditional_m2k_w)
    lines = _elements(linear_bridges, _gate_line, "linear_bridges")
    points = _elements(hinges, _gate_hinge, "hinges")
    total = _positive("heat_loss_w_k", fsum([plane] + [e["h_w_k"] for e in lines + points]))
    actual = _positive("r_reduced_m2k_w", area / total)
    result = dict(area_m2=area, r_reduced_m2k_w=actual, heat_loss_w_k=total,
                  planar_heat_loss_w_k=plane, linear_bridges=lines, hinges=points)
    if gsop is not None:
        requirement = {"required_m2k_w": gate_requirement(gsop=gsop, area_m2=area)}
        result["comparison"] = _compare_resistance(r_reduced_m2k_w=actual, requirement=requirement)
    return result


_ROOM_RH = {"residential": 55, "medical_education_care": 55, "kitchen": 60, "bathroom": 65,
            "heated_service_basement": 75, "heated_residential_attic": 55, "other_public": 50}


def saturated_vapor_pressure(*, temperature_c):
    """П. 8.6, (8.9). Давление насыщения в Па при температуре от −40 до +45 °C."""
    _check_numeric(temperature_c=temperature_c)
    if not -40 <= temperature_c <= 45:
        raise ValueError("Формула (8.9) применима от −40 до +45 °C")
    return 1.84e11 * exp(-5330 / (273 + temperature_c))


def dew_point(*, indoor_c, relative_humidity_pct):
    """П. 5.7, (8.3), (8.9). Температура насыщения при парциальном давлении, °C."""
    _check_numeric(relative_humidity_pct=relative_humidity_pct)
    if not 0 < relative_humidity_pct <= 100:
        raise ValueError("Относительная влажность должна быть в диапазоне (0; 100] %")
    saturated = saturated_vapor_pressure(temperature_c=indoor_c)
    if relative_humidity_pct == 100:
        return indoor_c
    partial = (relative_humidity_pct / 100) * saturated
    if partial < saturated_vapor_pressure(temperature_c=-40):
        raise ValueError("Точка росы ниже диапазона применимости (8.9)")
    return 5330 / log(1.84e11 / partial) - 273


def surface_temperature_check(*, indoor_c, min_surface_c, surface, room_type=None,
                              glazing_angle_deg=None, industrial=False, project_rh_pct=None):
    """П. 5.7. Сравнение минимума из расчёта поля или испытания с требуемой температурой."""
    _check_numeric(indoor_c=indoor_c, min_surface_c=min_surface_c)
    if type(industrial) is not bool:
        raise ValueError("industrial должно быть логическим значением")
    if surface not in ("opaque_enclosure", "glazing", "opaque_glazed_part"):
        raise ValueError("Выберите opaque_enclosure, glazing или opaque_glazed_part")
    vertical = False
    if surface != "opaque_enclosure":
        _check_numeric(glazing_angle_deg=glazing_angle_deg)
        if not 0 <= glazing_angle_deg <= 90:
            raise ValueError("Угол наклона к горизонту должен быть от 0 до 90°")
        vertical = glazing_angle_deg >= 45
    humidity = None
    if vertical and surface == "glazing":
        required = 0 if industrial else 3
        basis = "minimum_glazing_temperature"
    else:
        if vertical:
            humidity = 45
        elif room_type in _ROOM_RH:
            humidity = _ROOM_RH[room_type]
        elif room_type == "other" and project_rh_pct is not None:
            humidity = project_rh_pct
        else:
            raise ValueError("Укажите назначение помещения по 5.7 или other с проектной влажностью")
        required = dew_point(indoor_c=indoor_c, relative_humidity_pct=humidity)
        basis = "dew_point"
    return dict(basis=basis, required_min_c=required, relative_humidity_pct=humidity,
                min_surface_c=min_surface_c, meets_requirement=min_surface_c >= required)


def residential_glazing_mean_check(*, indoor_c, external_glazing_fraction, mean_glazing_surface_c=None):
    """П. 5.7. Для жилого помещения с долей остекления > 0,5 перепад ≤ 8 °C."""
    _check_numeric(indoor_c=indoor_c, external_glazing_fraction=external_glazing_fraction)
    if not 0 <= external_glazing_fraction <= 1:
        raise ValueError("Доля остекления должна быть от 0 до 1")
    if external_glazing_fraction <= 0.5:
        return {"applies": False}
    _check_numeric(mean_glazing_surface_c=mean_glazing_surface_c)
    difference = indoor_c - mean_glazing_surface_c
    return dict(applies=True, difference_c=difference, limit_c=8, meets_requirement=difference <= 8)
