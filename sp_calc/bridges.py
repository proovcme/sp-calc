"""Удельные потери теплоты через узлы по СП 50.13330.2024, Г.3–Г.5."""
from fractions import Fraction
from math import fsum

from .inertia import _inertia_profile
from .thermal import _check_numeric, _positive


def _delta_t(indoor_c, outdoor_c, thermal_inertia, layers):
    if (thermal_inertia is None) == (layers is None):
        raise ValueError("Укажите один источник D: layers или thermal_inertia")
    if layers is not None:
        thermal_inertia = sum(_inertia_profile(layers))
    _check_numeric(indoor_c=indoor_c, outdoor_c=outdoor_c)
    if not isinstance(thermal_inertia, Fraction):
        _check_numeric(thermal_inertia=thermal_inertia)
    if not 0 < thermal_inertia < 8.5:
        raise ValueError(f"Для метода Г.3–Г.5 требуется 0 < D < 8,5. Получено D = {float(thermal_inertia)!r}")
    return _positive("tв − tн", indoor_c - outdoor_c)


def _loss(name, value):
    _check_numeric(**{name: value})
    if value < 0:
        raise ValueError(f"{name} задаётся в направлении потерь теплоты и должно быть ≥ 0")
    return value


def surface_heat_flow_w(*, alpha_w_m2k, area_m2, air_c, mean_surface_c):
    """Г.5, (Г.13), (Г.14). Поток воздух → поверхность, Вт, по средней температуре."""
    _check_numeric(air_c=air_c, mean_surface_c=mean_surface_c)
    flow = (_positive("alpha_w_m2k", alpha_w_m2k) * _positive("area_m2", area_m2)
            * (air_c - mean_surface_c))
    _check_numeric(surface_heat_flow_w=flow)
    return flow


def _reference_loss(delta_t, *, area_per_m_m2_m, resistance_m2k_w):
    return delta_t * (_positive("area_per_m_m2_m", area_per_m_m2_m)
                      / _positive("resistance_m2k_w", resistance_m2k_w))


def linear_psi(*, indoor_c, outdoor_c, model_w_m, thermal_inertia=None, layers=None,
               reference_flows_w_m=None, reference_sections=None):
    """Г.3, (Г.8)–(Г.10). ψ = (Qᴸ − ΣQᵢ)/ΔT, Вт/(м·°C), при D < 8,5.

    Потери 2D-узла и однородных частей на метр стыка. Исходные однородные
    части задаются потоками либо площадями на метр и условными сопротивлениями.
    """
    dt = _delta_t(indoor_c, outdoor_c, thermal_inertia, layers)
    _loss("model_w_m", model_w_m)
    if (reference_flows_w_m is None) == (reference_sections is None):
        raise ValueError("Укажите один вид исходных данных: reference_flows_w_m или reference_sections")
    parts = reference_flows_w_m if reference_sections is None else reference_sections
    if not isinstance(parts, (list, tuple)) or not 1 <= len(parts) <= 2:
        raise ValueError("Нужны одна или две однородные части расчётной области")
    if reference_sections is None:
        flows = [_loss("reference_flows_w_m", value) for value in parts]
    else:
        try:
            flows = [_reference_loss(dt, **part) for part in parts]
        except TypeError as exc:
            raise ValueError(f"Некорректные данные однородной части: {exc}") from exc
    psi = (model_w_m - fsum(flows)) / dt
    _check_numeric(psi_w_mk=psi)
    return psi


def point_chi(*, indoor_c, outdoor_c, model_w, reference_w, thermal_inertia=None, layers=None):
    """Г.4, (Г.11)–(Г.12). χ = (Q − Q̃)/ΔT, Вт/°C, при D < 8,5.

    Два 3D-расчёта одного узла при одинаковых граничных условиях.
    model_w относится к одному включению, reference_w — к узлу без него.
    """
    dt = _delta_t(indoor_c, outdoor_c, thermal_inertia, layers)
    chi = (_loss("model_w", model_w) - _loss("reference_w", reference_w)) / dt
    _check_numeric(chi_w_k=chi)
    return chi
