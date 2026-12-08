"""Инерция однородной конструкции по СП 50.13330.2024, п. 6.5."""
from fractions import Fraction

from .thermal import _positive


def _material_d(*, thickness_m, conductivity_w_mk, heat_absorption_w_m2k, service_factor=1.0):
    # γ из (Г.7) относится к сопротивлению для теплопередачи. В (6.6) его нет.
    _positive("service_factor", service_factor)
    thickness = _positive("thickness_m", thickness_m)
    conductivity = _positive("conductivity_w_mk", conductivity_w_mk)
    absorption = _positive("heat_absorption_w_m2k", heat_absorption_w_m2k)
    # Суммируем десятичные исходные данные до перевода в float. Так точное
    # равенство 8,5 не превращается в «меньше» из-за округления слагаемых.
    return Fraction(str(thickness)) * Fraction(str(absorption)) / Fraction(str(conductivity))


def _inertia_profile(layers):
    if not isinstance(layers, (list, tuple)) or not layers:
        raise ValueError("layers должен содержать слои от внутренней поверхности к наружной")
    contributions = []
    exposed_to_outside_air = False
    for i, layer in enumerate(layers):
        if not isinstance(layer, dict):
            raise ValueError(f"layers[{i}] должен быть объектом")
        if "air_gap" in layer:
            if set(layer) != {"air_gap"} or layer["air_gap"] not in ("closed", "ventilated_to_outdoors"):
                raise ValueError(f"layers[{i}]: неверное описание воздушной прослойки")
            exposed_to_outside_air |= layer["air_gap"] == "ventilated_to_outdoors"
            contributions.append(0)
        elif exposed_to_outside_air:
            contributions.append(0)
        else:
            try:
                contributions.append(_material_d(**layer))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"layers[{i}]: {exc}") from exc
    return contributions


def wall_thermal_inertia(layers):
    """Безразмерное D = Σ(δᵢ/λᵢ)sᵢ, п. 6.5, (6.5), (6.6) и примечания 1–2.

    λ и s задаются для одних условий эксплуатации, s — для периода 24 ч.
    Нулевой вклад дают воздушные прослойки и слои снаружи прослойки,
    вентилируемой наружным воздухом.
    """
    return float(sum(_inertia_profile(layers)))
