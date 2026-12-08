"""Специальные требования к сопротивлению ограждений по разделу 5 СП 50.13330.2024."""

from bisect import bisect_left

from .thermal import _check_numeric, _positive

INSIDE_SURFACES = {
    "wall_floor_or_smooth_ceiling": 8.7,
    "ribbed_ceiling": 7.6,  # h/a > 0,3
    "skylight": 9.9,
}
DROP_ELEMENTS = ("wall", "roof_or_attic", "floor", "skylight")


def temperature_drop_limit(*, row: int, element: str, indoor_c=None, dew_point_c=None):
    """Таблица 5. Нормируемый перепад Δtн, °C, или None для ненормируемой позиции.

    row — позиция таблицы, выбираемая по назначению и режиму помещения.
    indoor_c и dew_point_c требуются для ячеек, зависящих от точки росы.
    """
    if type(row) is not int or row not in range(1, 6):
        raise ValueError("Позиция таблицы 5 должна быть целым числом от 1 до 5")
    if element not in DROP_ELEMENTS:
        raise ValueError(f"Вид ограждения должен быть одним из: {', '.join(DROP_ELEMENTS)}")
    if element == "skylight":
        if row == 4:
            return None
    elif row in (1, 2, 5):
        fixed = {1: (4.0, 3.0, 2.0), 2: (4.5, 4.0, 2.5), 5: (12.0, 12.0, 2.5)}
        return fixed[row][DROP_ELEMENTS.index(element)]
    elif element == "floor":
        return 2.5

    _check_numeric(indoor_c=indoor_c, dew_point_c=dew_point_c)
    gap = _positive("tв − tр", indoor_c - dew_point_c)
    if element == "wall" and row == 3:
        return min(gap, 7.0)
    if element == "roof_or_attic":
        scaled = 0.8 * gap
        return min(scaled, 6.0) if row == 3 else scaled
    return gap


def special_element_requirement(*, case: str, row: int, indoor_c: float, cold_side_c: float,
                                element="wall", surface=None, dew_point_c=None,
                                sensible_surplus_w_m3=None, relative_humidity_pct=None) -> dict:
    """СП 50.13330.2024, пп. 5.2–5.3, (5.4), таблицы 4–5. Rнорм, м²·°C/Вт.

    Для наружного ограждения cold_side_c — холодная пятидневка 0,92.
    Для partition это расчётная температура более холодного помещения.
    Для reconstruction инженер выбирает случай допустимого утепления изнутри.
    """
    if case not in ("reconstruction", "opaque_entrance_door", "partition", "high_heat_industrial"):
        raise ValueError("Неизвестный случай применения формулы (5.4)")
    _check_numeric(indoor_c=indoor_c, cold_side_c=cold_side_c)
    air_difference = _positive("tв − tн", indoor_c - cold_side_c)
    if case in ("reconstruction", "opaque_entrance_door") and element != "wall":
        raise ValueError("Для этого случая формулу (5.4) применяют к наружной стене")
    if case == "partition" and (air_difference <= 8 or element == "skylight"):
        raise ValueError("Для разделяющей конструкции нужен перепад > 8 °C и непрозрачное ограждение")
    if case == "high_heat_industrial":
        _check_numeric(sensible_surplus_w_m3=sensible_surplus_w_m3, relative_humidity_pct=relative_humidity_pct)
        if sensible_surplus_w_m3 <= 23 or not 0 < relative_humidity_pct <= 100:
            raise ValueError("Требуются избытки явной теплоты > 23 Вт/м³ и относительная влажность в диапазоне (0; 100]")
        if (row == 5) != (relative_humidity_pct <= 50):
            raise ValueError("По таблице 5 позиция 5 применяется при относительной влажности ≤ 50 %")
        if row not in (3, 4, 5):
            raise ValueError("Для производственного здания выберите позицию 3, 4 или 5 таблицы 5")
    elif row == 5:
        raise ValueError("Позиция 5 допускается для случая high_heat_industrial")

    delta = temperature_drop_limit(row=row, element=element, indoor_c=indoor_c, dew_point_c=dew_point_c)
    if delta is None:
        return {"case": case, "required_m2k_w": None}
    if surface is None:
        surface = "skylight" if element == "skylight" else "wall_floor_or_smooth_ceiling"
    if surface not in INSIDE_SURFACES or (surface == "skylight") != (element == "skylight"):
        raise ValueError("Тип внутренней поверхности должен соответствовать ограждению по таблице 4")
    if surface == "ribbed_ceiling" and element == "wall":
        raise ValueError("Коэффициент ребристого потолка применяется к перекрытиям и покрытиям")
    alpha = INSIDE_SURFACES[surface]
    required = air_difference / (alpha * delta)
    if case == "opaque_entrance_door":
        required *= 0.6
    _check_numeric(required_m2k_w=required)
    return {"case": case, "table_5_row": row, "delta_t_norm_c": delta,
            "alpha_inside_w_m2k": alpha, "required_m2k_w": required}


def gate_requirement(*, gsop: float, area_m2: float) -> float:
    """П. 5.8, таблица 8. Rнорм закрытых ворот, м²·°C/Вт, по ГСОП помещения."""
    _check_numeric(gsop=gsop)
    if gsop < 0:
        raise ValueError("ГСОП помещения должно быть ≥ 0")
    row = bisect_left((8, 14), _positive("area_m2", area_m2))
    column = bisect_left((3500, 7000), gsop)
    return ((0.64, 0.81, 0.93), (0.69, 0.87, 0.99), (0.74, 0.93, 1.05))[row][column]
