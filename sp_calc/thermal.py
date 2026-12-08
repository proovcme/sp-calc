"""СП 50.13330.2024. Идентификаторы и отпечаток проверенного источника в source.json."""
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


def heating_degree_days(*, indoor_c: float, period_mean_c: float, days: int) -> float:
    """СП 50.13330.2024, п. 5.2, (5.2). ГСОП = (tв − tот) × zот, °C·сут/год.

    Вариант для жилого здания. Оба климатических параметра относятся к
    периоду ≤ 8 °C по СП 131.13330, tв выбирают согласно п. 5.2 и ГОСТ 30494.
    """
    _check_numeric(indoor_c=indoor_c, period_mean_c=period_mean_c)
    if type(days) is not int or not 1 <= days <= 366:
        raise ValueError("days должно быть целым числом от 1 до 366")
    if period_mean_c > 8:
        raise ValueError("Средняя температура периода ≤ 8 °C превышает его порог")
    if indoor_c <= period_mean_c:
        raise ValueError("Для отопительного периода требуется tв > tот")
    result = (indoor_c - period_mean_c) * days
    _check_numeric(gsop=result)
    return result


def residential_wall_base_resistance(gsop: float) -> float:
    """СП 50.13330.2024, п. 5.2, табл. 3, поз. 1.1, гр. 3, прим. 1.

    Базовое R для стены = 0,00035 × ГСОП + 1,4, м²·°C/Вт. Пилот
    поддерживает интервал 1000–12000 °C·сут/год и обычный режим помещения.
    """
    _check_numeric(gsop=gsop)
    if not 1000 <= gsop <= 12000:
        raise ValueError("Поддерживаемый диапазон пилота по ГСОП от 1000 до 12000 °C·сут/год")
    return 0.00035 * gsop + 1.4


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


def residential_wall_requirement(*, gsop: float, nt: float = 1.0) -> dict:
    """П. 5.2, (5.1), (5.3), табл. 3. Rнорм = Rбаз × nₜ при mₚ = 1."""
    _check_numeric(nt=nt)
    if nt < 0:
        raise ValueError("nt должно быть ≥ 0")
    required = residential_wall_base_resistance(gsop) * nt
    _check_numeric(required_m2k_w=required)
    return {"mp": 1.0, "nt": nt, "required_m2k_w": required}
