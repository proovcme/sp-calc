"""Полы и стены в грунте по СП 50.13330.2024, Г.7."""

from math import fsum, isclose

from .thermal import _check_numeric, _positive
from .wall import _elements


def _nonnegative(name, value):
    _check_numeric(**{name: value})
    if value < 0:
        raise ValueError(f"{name} должно быть ≥ 0")
    return value


def rectangular_floor_zones(*, length_m, width_m, mean_buried_wall_height_m=0):
    """Рис. Г.1. Площади зон I–IV прямоугольного пола и эффективной полосы."""
    length = _positive("length_m", length_m)
    width = _positive("width_m", width_m)
    offset = _nonnegative("mean_buried_wall_height_m", mean_buried_wall_height_m) / 2
    perimeter = 2 * (length + width)
    area = length * width

    def inside(depth):
        inset = max(0, depth - offset)
        return max(0, length - 2 * inset) * max(0, width - 2 * inset)

    previous = area
    zones = []
    for depth in (2, 4, 6):
        remaining = inside(depth)
        strip_width = min(2, max(0, offset - (depth - 2)))
        zones.append(previous - remaining + perimeter * strip_width)
        previous = remaining
    zones.append(previous + perimeter * max(0, offset - 6))
    return {"area_m2": area, "effective_strip_area_m2": perimeter * offset, "zone_areas_m2": zones}


def uniform_buried_wall_zones(*, perimeter_m, depth_m):
    """Рис. Г.2. Площади полос стены постоянной глубины от уровня земли."""
    perimeter = _positive("perimeter_m", perimeter_m)
    depth = _positive("depth_m", depth_m)
    heights = [max(0, min(2, depth - lower)) for lower in (0, 2, 4)]
    heights.append(max(0, depth - 6))
    return {"area_m2": perimeter * depth, "zone_areas_m2": [perimeter * height for height in heights]}


def _edge(*, length_m, psi_w_mk):
    _check_numeric(psi_w_mk=psi_w_mk)
    return _positive("length_m", length_m) * psi_w_mk


def _ground_resistance(*, area_m2, zone_areas_m2, effective_strip_area_m2, table,
                       soil_conductivity_w_mk, insulation_thickness_m, insulation_conductivity_w_mk,
                       edge_heat_loss_w_k):
    area = _positive("area_m2", area_m2)
    strip = _nonnegative("effective_strip_area_m2", effective_strip_area_m2)
    if not isinstance(zone_areas_m2, (list, tuple)) or len(zone_areas_m2) != 4:
        raise ValueError("Укажите площади четырёх зон I–IV, включая нули")
    areas = [_nonnegative("zone_area_m2", value) for value in zone_areas_m2]
    if not isclose(fsum(areas), area + strip, rel_tol=1e-10):
        raise ValueError("Сумма площадей зон должна равняться площади конструкции с эффективной полосой")
    soil = _positive("soil_conductivity_w_mk", soil_conductivity_w_mk)
    thickness = _nonnegative("insulation_thickness_m", insulation_thickness_m)
    if thickness and insulation_conductivity_w_mk is None:
        raise ValueError("Для утепляющего слоя нужна расчётная теплопроводность")
    insulation = 0.0 if insulation_conductivity_w_mk is None else (
        thickness / _positive("insulation_conductivity_w_mk", insulation_conductivity_w_mk)
    )
    zones = []
    for zone, zone_area, base in zip(("I", "II", "III", "IV"), areas, table):
        resistance = base * (1.6 / soil) + insulation
        zones.append(dict(zone=zone, area_m2=zone_area, r_m2k_w=resistance, h_w_k=zone_area / resistance))
    total = _positive("heat_loss_w_k", fsum(z["h_w_k"] for z in zones) + edge_heat_loss_w_k)
    return {"area_m2": area, "effective_strip_area_m2": strip, "zones": zones,
            "edge_heat_loss_w_k": edge_heat_loss_w_k, "heat_loss_w_k": total, "r_reduced_m2k_w": area / total}


def ground_floor_resistance(*, area_m2, zone_areas_m2, grade_edges, buried_edges,
                            effective_strip_area_m2=0, soil_conductivity_w_mk=1.6,
                            insulation_thickness_m=0, insulation_conductivity_w_mk=None):
    """Г.7, (Г.15), (Г.16), таблица Г.3. Готовые площади зон и ψ из СП 230.

    grade_edges и buried_edges — списки участков с length_m и psi_w_mk.
    Площадь в числителе — физическая площадь пола. В площадях зон учитывают
    эффективную полосу для заглублённого пола согласно рис. Г.1.
    """
    grade = fsum(_elements(grade_edges, _edge, "grade_edges"))
    buried = fsum(_elements(buried_edges, _edge, "buried_edges"))
    result = _ground_resistance(
        area_m2=area_m2, zone_areas_m2=zone_areas_m2, effective_strip_area_m2=effective_strip_area_m2,
        table=(2.1, 3.8, 5.2, 7.7), soil_conductivity_w_mk=soil_conductivity_w_mk,
        insulation_thickness_m=insulation_thickness_m, insulation_conductivity_w_mk=insulation_conductivity_w_mk,
        edge_heat_loss_w_k=grade + buried,
    )
    return {**result, "grade_edge_heat_loss_w_k": grade, "buried_edge_heat_loss_w_k": buried}


def buried_wall_resistance(*, area_m2, zone_areas_m2, grade_edges, soil_conductivity_w_mk=1.6,
                           insulation_thickness_m=0, insulation_conductivity_w_mk=None):
    """Г.7, (Г.17), (Г.18), таблица Г.4. Стены в грунте и край на уровне земли."""
    edge = fsum(_elements(grade_edges, _edge, "grade_edges"))
    return _ground_resistance(
        area_m2=area_m2, zone_areas_m2=zone_areas_m2, effective_strip_area_m2=0,
        table=(1.05, 1.9, 2.6, 3.85), soil_conductivity_w_mk=soil_conductivity_w_mk,
        insulation_thickness_m=insulation_thickness_m, insulation_conductivity_w_mk=insulation_conductivity_w_mk,
        edge_heat_loss_w_k=edge,
    )


def annual_ground_heat_loss(*, heat_loss_w_k, mean_indoor_c, mean_outdoor_year_c, days=365):
    """Г.7, последний абзац. Передача тепла за весь год, кВт·ч."""
    coefficient = _nonnegative("heat_loss_w_k", heat_loss_w_k)
    _check_numeric(mean_indoor_c=mean_indoor_c, mean_outdoor_year_c=mean_outdoor_year_c)
    if type(days) is not int or days not in (365, 366):
        raise ValueError("Укажите длительность полного года, 365 или 366 суток")
    difference = _nonnegative("mean_indoor_c − mean_outdoor_year_c", mean_indoor_c - mean_outdoor_year_c)
    result = coefficient * difference * days * 24 / 1000
    _check_numeric(annual_heat_loss_kwh=result)
    return result
