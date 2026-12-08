"""СП 50.13330.2024. Идентификаторы и отпечаток проверенного источника в source.json."""
from bisect import bisect_left
from math import isfinite


def _check_numeric(**values):
    for name, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} должно быть числом")
        if not isfinite(value):
            raise ValueError(f"{name} должно быть конечным")


def _positive(name, value):
    _check_numeric(**{name: value})
    if value <= 0:
        raise ValueError(f"{name} должно быть больше нуля")
    return value


def heating_degree_days(*, indoor_c: float, period_mean_c: float, days: int,
                        period_limit_c: int = 8) -> float:
    """СП 50.13330.2024, п. 5.2, (5.2). ГСОП = (tв − tот) × zот, °C·сут/год.

    Климатические параметры относятся к одному периоду ≤ 8 или ≤ 10 °C
    по СП 131.13330. Порог выбирают по назначению здания согласно п. 5.2.
    """
    _check_numeric(indoor_c=indoor_c, period_mean_c=period_mean_c)
    if type(days) is not int or not 1 <= days <= 366:
        raise ValueError("days должно быть целым числом от 1 до 366")
    if period_limit_c not in (8, 10):
        raise ValueError("Порог отопительного периода должен быть 8 или 10 °C")
    if period_mean_c > period_limit_c:
        raise ValueError("Средняя температура отопительного периода превышает его порог")
    if indoor_c <= period_mean_c:
        raise ValueError("Для отопительного периода требуется tв > tот")
    result = (indoor_c - period_mean_c) * days
    _check_numeric(gsop=result)
    return result


# СП 50.13330.2024, таблица 3. Для каждого столбца сначала значения
# по возрастанию ГСОП, затем коэффициенты (a, b), если они приведены.
GSOP_POINTS = (1000, 2000, 4000, 6000, 8000, 10000, 12000)
ENVELOPE_ELEMENTS = ("wall", "roof_or_driveway", "attic_basement_or_ground", "glazing", "skylight")

_RESIDENTIAL_WALL = ((1.75, 2.1, 2.8, 3.5, 4.2, 4.9, 5.6), (0.00035, 1.4))
_RESIDENTIAL_ROOF = ((2.7, 3.2, 4.2, 5.2, 6.2, 7.2, 8.2), (0.0005, 2.2))
_RESIDENTIAL_FLOOR = ((2.35, 2.8, 3.7, 4.6, 5.5, 6.4, 7.3), (0.00045, 1.9))
_STANDARD_GLAZING = ((0.49, 0.49, 0.63, 0.73, 0.75, 0.77, 0.8), None)
_STANDARD_SKYLIGHT = ((0.28, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55), (0.000025, 0.25))
_TABLE_3 = {
    "1.1": (_RESIDENTIAL_WALL, _RESIDENTIAL_ROOF, _RESIDENTIAL_FLOOR, _STANDARD_GLAZING, _STANDARD_SKYLIGHT),
    "1.2": (_RESIDENTIAL_WALL, _RESIDENTIAL_ROOF, _RESIDENTIAL_FLOOR,
            ((0.3, 0.3, 0.45, 0.6, 0.7, 0.75, 0.8), None), _STANDARD_SKYLIGHT),
    "2": (((1.5, 1.8, 2.4, 3.0, 3.6, 4.2, 4.8), (0.0003, 1.2)),
          ((1.5, 2, 2.8, 3.4, 3.9, 4.4, 4.8), None),
          ((1.2, 1.6, 2.2, 2.7, 3.1, 3.5, 3.8), None), _STANDARD_GLAZING, _STANDARD_SKYLIGHT),
    "3": (((1.2, 1.4, 1.8, 2.2, 2.6, 3.0, 3.4), (0.0002, 1.0)),
          ((1.5, 2, 2.8, 3.4, 3.9, 4.4, 4.8), None),
          ((1.2, 1.6, 2.2, 2.7, 3.1, 3.5, 3.8), None),
          ((0.23, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5), (0.000025, 0.2)),
          ((0.18, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45), (0.000025, 0.15))),
}


def envelope_base_resistance(*, gsop: float, category: str, element: str) -> float:
    """СП 50.13330.2024, таблица 3, прим. 1. Базовое R, м²·°C/Вт.

    ГСОП в °C·сут/год. Линейная интерполяция между точками по письму
    ФАУ ФЦС от 10.12.2024 № Исх-9338. За краем таблицы применяются a и b,
    если они заданы, с учётом верхней отсечки для графы 6.
    """
    _positive("gsop", gsop)
    if not isinstance(category, str) or category not in _TABLE_3:
        raise ValueError("Категория таблицы 3 должна быть 1.1, 1.2, 2 или 3")
    if element not in ENVELOPE_ELEMENTS:
        raise ValueError(f"Вид ограждения должен быть одним из: {', '.join(ENVELOPE_ELEMENTS)}")
    values, coefficients = _TABLE_3[category][ENVELOPE_ELEMENTS.index(element)]
    index = bisect_left(GSOP_POINTS, gsop)
    if index < len(GSOP_POINTS) and gsop == GSOP_POINTS[index]:
        return float(values[index])
    if element == "glazing" and gsop > GSOP_POINTS[-1]:
        return values[-1]
    if 0 < index < len(GSOP_POINTS):
        lower, upper = GSOP_POINTS[index - 1:index + 1]
        fraction = (gsop - lower) / (upper - lower)
        return values[index - 1] + (values[index] - values[index - 1]) * fraction
    if coefficients is None:
        raise ValueError("Для этой позиции таблицы 3 вне диапазона 1000–12000 отсутствуют коэффициенты a и b")
    a, b = coefficients
    return a * gsop + b


def residential_wall_base_resistance(gsop: float) -> float:
    """Базовое R жилой стены, таблица 3, поз. 1.1, в прежнем диапазоне API."""
    _check_numeric(gsop=gsop)
    if not 1000 <= gsop <= 12000:
        raise ValueError("Поддерживаемый диапазон пилота по ГСОП от 1000 до 12000 °C·сут/год")
    return envelope_base_resistance(gsop=gsop, category="1.1", element="wall")


def temperature_factor(*, indoor_c: float, period_mean_c: float,
                       fragment_warm_side_c=None, fragment_cold_side_c=None) -> float:
    """СП 50.13330.2024, п. 5.2, (5.3). nₜ = (tв* − tот*) / (tв − tот).

    indoor_c и period_mean_c — температуры для ГСОП. Для каждой стороны
    фрагмента можно указать свою среднюю температуру за отопительный период.
    Пропущенная температура стороны берётся из исходных для ГСОП.
    """
    if fragment_warm_side_c is None:
        fragment_warm_side_c = indoor_c
    if fragment_cold_side_c is None:
        fragment_cold_side_c = period_mean_c
    _check_numeric(indoor_c=indoor_c, period_mean_c=period_mean_c,
                   fragment_warm_side_c=fragment_warm_side_c, fragment_cold_side_c=fragment_cold_side_c)
    base_difference = _positive("tв − tот", indoor_c - period_mean_c)
    if fragment_warm_side_c < fragment_cold_side_c:
        raise ValueError("Температура тёплой стороны фрагмента должна быть ≥ температуры холодной стороны")
    factor = (fragment_warm_side_c - fragment_cold_side_c) / base_difference
    _check_numeric(nt=factor)
    return factor


def _requirement(base, nt):
    _check_numeric(nt=nt)
    if nt < 0:
        raise ValueError("nt должно быть ≥ 0")
    required = base * nt
    _check_numeric(required_m2k_w=required)
    return {"mp": 1.0, "nt": nt, "required_m2k_w": required}


def envelope_requirement(*, gsop: float, category: str, element: str, nt: float = 1.0) -> dict:
    """П. 5.2, (5.1), (5.3), таблица 3. Rнорм = Rбаз × nₜ при mₚ = 1."""
    base = envelope_base_resistance(gsop=gsop, category=category, element=element)
    return {"base_m2k_w": base, **_requirement(base, nt)}


def residential_wall_requirement(*, gsop: float, nt: float = 1.0) -> dict:
    """П. 5.2, (5.1), (5.3), таблица 3. Требование для наружной жилой стены."""
    return _requirement(residential_wall_base_resistance(gsop), nt)
