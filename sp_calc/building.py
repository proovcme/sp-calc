"""Комплексное требование к теплозащите по СП 50.13330.2024, 5.5–5.6 и приложение Д."""

from math import fsum, isclose, sqrt

from .thermal import _check_numeric, _positive

_TABLE_7_GSOP = {1000: 0, 3000: 1, 5000: 2, 8000: 3, 12000: 4}
_TABLE_7 = {
    150: (1.206, 0.892, 0.708, 0.541, 0.411),
    300: (0.957, 0.708, 0.562, 0.429, 0.326),
    600: (0.759, 0.562, 0.446, 0.341, 0.259),
    1200: (0.606, 0.449, 0.356, 0.272, 0.207),
    2500: (0.486, 0.360, 0.286, 0.218, 0.166),
    6000: (0.391, 0.289, 0.229, 0.175, 0.133),
    15000: (0.327, 0.242, 0.192, 0.146, 0.111),
    50000: (0.277, 0.205, 0.162, 0.124, 0.094),
    200000: (0.246, 0.182, 0.145, 0.111, 0.084),
}


def building_thermal_requirement(*, heated_volume_m3: float, gsop: float) -> dict:
    """П. 5.5, таблица 7 и примечания, (5.5), (5.6). kоб,тр в Вт/(м³·°C).

    На точных узлах берётся таблица. Между узлами и при V > 200 000 м³
    норматив равен максимуму двух формул. Поддержаны V ≥ 150 м³ и ГСОП
    от 1000 до 12000 °C·сут/год, для которых в п. 5.5 задан способ расчёта.
    """
    _check_numeric(heated_volume_m3=heated_volume_m3, gsop=gsop)
    if heated_volume_m3 < min(_TABLE_7) or not min(_TABLE_7_GSOP) <= gsop <= max(_TABLE_7_GSOP):
        raise ValueError("Для норматива таблицы 7 требуются Vот ≥ 150 м³ и ГСОП от 1000 до 12000 °C·сут/год")
    if heated_volume_m3 in _TABLE_7 and gsop in _TABLE_7_GSOP:
        return {"required_w_m3k": _TABLE_7[heated_volume_m3][_TABLE_7_GSOP[gsop]], "basis": "table_7"}

    if heated_volume_m3 <= 960:
        volume_factor = 4.74 / heated_volume_m3 ** (1 / 3)
    else:
        volume_factor = 0.16 + 10 / sqrt(heated_volume_m3)
    by_volume = volume_factor / (0.00013 * gsop + 0.61)
    lower_limit = 8.5 / sqrt(gsop)
    return {
        "required_w_m3k": max(by_volume, lower_limit),
        "basis": "formula_5_5" if by_volume >= lower_limit else "formula_5_6",
        "formula_5_5_w_m3k": by_volume,
        "formula_5_6_w_m3k": lower_limit,
    }


def _rows(items, group, dimensions):
    if not isinstance(items, (list, tuple)):
        raise ValueError(f"{group} должно быть списком")
    columns = ("name", *dimensions)
    for index, item in enumerate(items):
        where = f"{group}[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where} должен быть объектом")
        if not all(key in item for key in columns):
            raise ValueError(f"{where}: требуются поля {', '.join(columns)}")
        unknown = sorted(str(key) for key in set(item).difference(columns, ("nt", "calculation_reference")))
        if unknown:
            raise ValueError(f"{where}: неизвестные поля {', '.join(unknown)}")
        if not isinstance(item["name"], str) or not item["name"].strip():
            raise ValueError(f"{where}: укажите наименование элемента")
        nt = item.get("nt", 1.0)
        _check_numeric(nt=nt)
        if nt < 0:
            raise ValueError(f"{where}: nt должно быть ≥ 0")
        yield {**item, "nt": nt}


def _planar_contributions(items, group, resistance_key):
    for row in _rows(items, group, ("area_m2", resistance_key)):
        area = _positive("area_m2", row["area_m2"])
        resistance = _positive(resistance_key, row[resistance_key])
        yield {**row, "heat_loss_w_k": row["nt"] * (area / resistance)}


def _bridge_contributions(items, group, quantity_key, coefficient_key):
    for row in _rows(items, group, (quantity_key, coefficient_key)):
        quantity = _positive(quantity_key, row[quantity_key])
        if quantity_key == "count" and type(quantity) is not int:
            raise ValueError("count должно быть целым числом")
        coefficient = row[coefficient_key]
        _check_numeric(**{coefficient_key: coefficient})
        yield {**row, "heat_loss_w_k": row["nt"] * (quantity * coefficient)}


def building_thermal_characteristic(*, heated_volume_m3: float, gsop=None, fragments=None,
                                    planar_elements=None, linear_bridges=None, point_bridges=None) -> dict:
    """П. 5.6, Д.1–Д.4. kоб = H/Vот, Вт/(м³·°C).

    Для Д.1 передаются fragments с Rпр. Для Д.4 передаются planar_elements с
    Rусл и оба списка неоднородностей. Все площади — по внутреннему обмеру
    одной замкнутой оболочки; линейные и точечные элементы не дублируют
    вклад плоских участков. При заданном ГСОП добавляется оценка по п. 5.5.
    """
    volume = _positive("heated_volume_m3", heated_volume_m3)
    if fragments is not None:
        if any(group is not None for group in (planar_elements, linear_bridges, point_bridges)):
            raise ValueError("Укажите либо фрагменты по (Д.1), либо плоские, линейные и точечные элементы по (Д.4)")
        planar = list(_planar_contributions(fragments, "fragments", "r_reduced_m2k_w"))
        report = {"method": "Д.1", "fragments": planar}
        contributions = planar
    else:
        planar = list(_planar_contributions(planar_elements, "planar_elements", "r_conditional_m2k_w"))
        lines = list(_bridge_contributions(linear_bridges, "linear_bridges", "length_m", "psi_w_mk"))
        points = list(_bridge_contributions(point_bridges, "point_bridges", "count", "chi_w_k"))
        report = {"method": "Д.4", "planar_elements": planar, "linear_bridges": lines, "point_bridges": points}
        contributions = planar + lines + points
    if not planar:
        raise ValueError("Укажите площади фрагментов замкнутой оболочки")
    area = _positive("envelope_area_m2", fsum(row["area_m2"] for row in planar))
    total = fsum(row["heat_loss_w_k"] for row in contributions)
    _check_numeric(heat_loss_w_k=total)
    if total < 0:
        raise ValueError("Суммарные потери H не могут быть отрицательными")
    for row in contributions:
        row["share_pct"] = 100 * (row["heat_loss_w_k"] / total) if total else None
    actual = total / volume
    overall = total / area
    compactness = area / volume
    _check_numeric(k_building_w_m3k=actual, k_overall_w_m2k=overall, compactness_m_inv=compactness)
    report.update(heated_volume_m3=volume, envelope_area_m2=area, heat_loss_w_k=total,
                  k_overall_w_m2k=overall, compactness_m_inv=compactness, k_building_w_m3k=actual)
    if gsop is not None:
        requirement = building_thermal_requirement(heated_volume_m3=volume, gsop=gsop)
        required = requirement["required_w_m3k"]
        # Десятичные исходные данные вроде 106,2/150 могут дать разницу
        # в несколько машинных разрядов при точном равенстве нормативу.
        margin = 0.0 if isclose(actual, required, rel_tol=1e-15) else required - actual
        report["comparison"] = {
            "gsop": gsop, **requirement, "margin_w_m3k": margin,
            "meets_building_requirement": margin >= 0,
        }
    return report
