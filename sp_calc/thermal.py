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
