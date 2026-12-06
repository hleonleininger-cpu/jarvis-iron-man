"""Umrechnungen (M4.13): Länge, Gewicht, Volumen, Fläche, Geschwindigkeit, Zeit, Daten und
Temperatur. Gerechnet wird hier, nicht im Modell: kleine Modelle verrechnen sich bei
Einheiten oft. Währungen fehlen bewusst (bräuchten tagesaktuelle Kurse aus dem Netz).
"""

import unicodedata

# Je Größe: Einheit -> Faktor zur Basiseinheit. Schlüssel klein und ohne Punkt.
_UNITS: dict[str, dict[str, float]] = {
    "länge": {
        "mm": 0.001, "millimeter": 0.001,
        "cm": 0.01, "zentimeter": 0.01,
        "dm": 0.1, "dezimeter": 0.1,
        "m": 1.0, "meter": 1.0,
        "km": 1000.0, "kilometer": 1000.0,
        "in": 0.0254, "zoll": 0.0254, "inch": 0.0254,
        "ft": 0.3048, "fuß": 0.3048, "fuss": 0.3048, "feet": 0.3048, "foot": 0.3048,
        "yd": 0.9144, "yard": 0.9144, "yards": 0.9144,
        "mi": 1609.344, "meile": 1609.344, "meilen": 1609.344, "mile": 1609.344, "miles": 1609.344,
        "sm": 1852.0, "seemeile": 1852.0, "seemeilen": 1852.0,
    },
    "gewicht": {
        "mg": 1e-6, "milligramm": 1e-6,
        "g": 0.001, "gramm": 0.001,
        "kg": 1.0, "kilogramm": 1.0, "kilo": 1.0,
        "t": 1000.0, "tonne": 1000.0, "tonnen": 1000.0,
        "oz": 0.028349523125, "unze": 0.028349523125, "unzen": 0.028349523125,
        "lb": 0.45359237, "lbs": 0.45359237, "pfund": 0.5, "pound": 0.45359237,
        "pounds": 0.45359237,
    },
    "volumen": {
        "ml": 0.001, "milliliter": 0.001,
        "cl": 0.01, "zentiliter": 0.01,
        "dl": 0.1, "deziliter": 0.1,
        "l": 1.0, "liter": 1.0,
        "m3": 1000.0, "kubikmeter": 1000.0,
        "gal": 3.785411784, "gallone": 3.785411784, "gallonen": 3.785411784,
        "gallon": 3.785411784,
        "cup": 0.2365882365, "tasse": 0.2365882365,
        "floz": 0.0295735295625,
    },
    "fläche": {
        "mm2": 1e-6, "cm2": 1e-4, "m2": 1.0, "quadratmeter": 1.0,
        "km2": 1e6, "quadratkilometer": 1e6,
        "ha": 1e4, "hektar": 1e4, "ar": 100.0,
        "acre": 4046.8564224, "acres": 4046.8564224,
        "ft2": 0.09290304, "sqft": 0.09290304,
    },
    "geschwindigkeit": {
        "m/s": 1.0, "km/h": 1 / 3.6, "kmh": 1 / 3.6,
        "mph": 0.44704, "kn": 0.514444, "knoten": 0.514444,
    },
    "zeit": {
        "ms": 0.001, "millisekunde": 0.001, "millisekunden": 0.001,
        "s": 1.0, "sek": 1.0, "sekunde": 1.0, "sekunden": 1.0,
        "min": 60.0, "minute": 60.0, "minuten": 60.0,
        "h": 3600.0, "std": 3600.0, "stunde": 3600.0, "stunden": 3600.0,
        "tag": 86400.0, "tage": 86400.0, "d": 86400.0,
        "woche": 604800.0, "wochen": 604800.0,
        "jahr": 31557600.0, "jahre": 31557600.0,
    },
    "daten": {
        "bit": 0.125, "b": 1.0, "byte": 1.0, "bytes": 1.0,
        "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12,
        "kib": 1024.0, "mib": 1024.0**2, "gib": 1024.0**3, "tib": 1024.0**4,
    },
}  # fmt: skip

_TEMPERATURE = {
    "c": "C", "°c": "C", "celsius": "C", "grad": "C", "gradcelsius": "C",
    "f": "F", "°f": "F", "fahrenheit": "F",
    "k": "K", "kelvin": "K",
}  # fmt: skip


def _key(unit: str) -> str:
    text = unicodedata.normalize("NFC", unit).casefold().strip().rstrip(".")
    text = text.replace(" ", "").replace("²", "2").replace("³", "3")
    return text.replace("stundenkilometer", "km/h").replace("kilometerprostunde", "km/h")


def _find(unit: str) -> tuple[str, float] | None:
    key = _key(unit)
    for quantity, units in _UNITS.items():
        if key in units:
            return quantity, units[key]
    return None


def _to_kelvin(value: float, scale: str) -> float:
    if scale == "C":
        return value + 273.15
    if scale == "F":
        return (value - 32) * 5 / 9 + 273.15
    return value


def _from_kelvin(value: float, scale: str) -> float:
    if scale == "C":
        return value - 273.15
    if scale == "F":
        return (value - 273.15) * 9 / 5 + 32
    return value


def _round(value: float) -> float:
    """Sinnvoll gerundet: 4 signifikante Stellen, aber nie mehr als 6 Nachkommastellen."""
    if value == 0:
        return 0.0
    rounded = float(f"{value:.4g}") if abs(value) < 1e4 else round(value, 1)
    return round(rounded, 6)


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Rechnet um; ValueError mit deutscher Meldung bei unbekannten oder unpassenden Einheiten."""
    source, target = _key(from_unit), _key(to_unit)
    if source in _TEMPERATURE or target in _TEMPERATURE:
        if source not in _TEMPERATURE or target not in _TEMPERATURE:
            raise ValueError(f"'{from_unit}' und '{to_unit}' passen nicht zusammen.")
        kelvin = _to_kelvin(value, _TEMPERATURE[source])
        return _round(_from_kelvin(kelvin, _TEMPERATURE[target]))
    found_from, found_to = _find(from_unit), _find(to_unit)
    if found_from is None:
        raise ValueError(f"Die Einheit '{from_unit}' kenne ich nicht.")
    if found_to is None:
        raise ValueError(f"Die Einheit '{to_unit}' kenne ich nicht.")
    if found_from[0] != found_to[0]:
        raise ValueError(
            f"'{from_unit}' ({found_from[0]}) lässt sich nicht in '{to_unit}' ({found_to[0]}) "
            "umrechnen."
        )
    return _round(value * found_from[1] / found_to[1])
