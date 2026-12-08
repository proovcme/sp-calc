"""Надземная наружная стена с гладкой внутренней поверхностью и материальными слоями."""
from functools import partial
from math import fsum

from .bridges import linear_psi, point_chi
from .inertia import _inertia_profile
from .thermal import _check_numeric, _positive, residential_wall_requirement


def _elements(rows, calculate, group):
    if not isinstance(rows, (list, tuple)):
        raise ValueError(f"{group} должно быть списком")
    results = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"{group}[{i}] должен быть объектом")
        try:
            results.append(calculate(**row))
        except (TypeError, ValueError, ArithmeticError) as exc:
            raise ValueError(f"{group}[{i}]: {exc}") from exc
    return results


def _layer(thickness_m, conductivity_w_mk, service_factor=1.0, heat_absorption_w_m2k=None):
    """Термическое сопротивление материального слоя, (Г.7)."""
    return (_positive("thickness_m", thickness_m) / _positive("conductivity_w_mk", conductivity_w_mk)
            * _positive("service_factor", service_factor))


def _section(name, area_m2, layers):
    _positive("area_m2", area_m2)
    if not layers:
        raise ValueError("У участка стены должен быть хотя бы один слой")
    # Табл. 4, поз. 1 и табл. 6, поз. 1. Зимний режим наружной стены.
    resistance = 1 / 8.7 + fsum(_elements(layers, _layer, "layers")) + 1 / 23
    _positive("section_resistance", resistance)
    section = dict(name=name, area_m2=area_m2, r_m2k_w=resistance, h_w_k=area_m2 / resistance)
    if any("heat_absorption_w_m2k" in layer for layer in layers):
        terms = _inertia_profile(layers)
        section["layer_thermal_inertia"] = [float(term) for term in terms]
        section["thermal_inertia"] = sum(terms)
    return section


def _coefficient(given, field, calculate, key, sections):
    if (given is None) == (field is None):
        raise ValueError(f"Укажите один источник: {key} или field")
    if field is None:
        _check_numeric(**{key: given})
        return given
    if not isinstance(field, dict):
        raise ValueError("field должен содержать параметры температурного поля")
    params = field.copy()
    selected = params.pop("section_names", None)
    if "layers" in params:
        raise ValueError("Для узла стены укажите section_names, чтобы использовать слои из sections")
    if selected is None and not any("thermal_inertia" in section for section in sections):
        return calculate(**params)  # Совместимость с исходными данными версии 0.3.
    if "thermal_inertia" in params:
        raise ValueError("Для поля с данными участков D вычисляется только из слоёв стены")
    if selected is None and len(sections) == 1:
        selected = [sections[0]["name"]]
    if not isinstance(selected, (list, tuple)) or not selected:
        raise ValueError("В field.section_names укажите участки однородной конструкции узла")
    inertia = []
    for name in selected:
        matches = [s for s in sections if s["name"] == name]
        if len(matches) != 1 or "thermal_inertia" not in matches[0]:
            raise ValueError(f"Для участка {name!r} нужна однозначная ссылка и теплоусвоение всех слоёв")
        inertia.append(matches[0]["thermal_inertia"])
    # Для нескольких однородных частей условие должно выполняться для каждой.
    return calculate(**params, thermal_inertia=max(inertia))


def _line(sections, /, name, length_m, psi_w_mk=None, field=None):
    _positive("length_m", length_m)
    psi_w_mk = _coefficient(psi_w_mk, field, linear_psi, "psi_w_mk", sections)
    return dict(name=name, length_m=length_m, psi_w_mk=psi_w_mk, h_w_k=length_m * psi_w_mk)


def _point(sections, /, name, count, chi_w_k=None, field=None):
    if type(count) is not int or count < 1:
        raise ValueError("count должно быть положительным целым числом")
    chi_w_k = _coefficient(chi_w_k, field, point_chi, "chi_w_k", sections)
    return dict(name=name, count=count, chi_w_k=chi_w_k, h_w_k=count * chi_w_k)


def wall_resistance(*, sections, linear_bridges, point_bridges):
    """СП 50.13330.2024, Г.1–Г.2, (Г.1)–(Г.7). Rпр = A / ΣH, м²·°C/Вт.

    Площади непересекающихся участков в м² без заполнений проёмов. Длины
    и количества на весь фрагмент. Пустой список означает отсутствие узлов
    соответствующего типа. Каждый узел принимает готовый ψ или χ либо результаты поля.
    """
    parts = _elements(sections, _section, "sections")
    lines = _elements(linear_bridges, partial(_line, parts), "linear_bridges")
    points = _elements(point_bridges, partial(_point, parts), "point_bridges")
    # Для JSON округляем только после проверки узлов по точному значению D.
    for section in parts:
        if "thermal_inertia" in section:
            section["thermal_inertia"] = float(section["thermal_inertia"])
    area = _positive("wall_area_m2", fsum(p["area_m2"] for p in parts))
    planar_h = _positive("planar_h_w_k", fsum(p["h_w_k"] for p in parts))
    total_h = _positive("total_h_w_k", fsum(p["h_w_k"] for p in parts + lines + points))
    r_actual = _positive("r_reduced", area / total_h)
    r_uniform = _positive("r_conditional", area / planar_h)
    return {
        "area_m2": area, "sections": parts, "linear_bridges": lines, "point_bridges": points,
        "u_reduced_w_m2k": _positive("u_reduced", total_h / area),
        "r_conditional_m2k_w": r_uniform, "r_reduced_m2k_w": r_actual,
        "homogeneity_factor": _positive("homogeneity_factor", planar_h / total_h),
    }


def _compare_resistance(*, r_reduced_m2k_w, requirement):
    _positive("r_reduced_m2k_w", r_reduced_m2k_w)
    required = requirement["required_m2k_w"]
    return {
        **requirement,
        "margin_m2k_w": r_reduced_m2k_w - required,
        "meets_element_requirement": r_reduced_m2k_w >= required,
    }


def compare_residential_wall(*, gsop, r_reduced_m2k_w, nt=1.0):
    """Пп. 5.1а и 5.2, (5.1), (5.3). Rпр ≥ Rнорм для наружной жилой стены."""
    return _compare_resistance(r_reduced_m2k_w=r_reduced_m2k_w,
                               requirement=residential_wall_requirement(gsop=gsop, nt=nt))
