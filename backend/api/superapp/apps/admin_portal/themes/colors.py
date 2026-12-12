"""Custom colours: one brand colour (#RRGGBB) becomes the accent tokens of light and dark mode.

Every derived colour is checked against WCAG 2 contrast, not picked by eye: text in the accent colour reads at 4.5:1
or more on the page and its panels, and the label on an accent button too (white, or the theme's darkest text when
white would not reach it). Steps are made in OKLCH, so lighter and darker shades keep the colour's hue. The first
chart series is the accent moved into the lightness band the dataviz method allows for series (CHART_BANDS).

    accent_tokens("#314EF4")            {"light": {"primary": ..., ...}, "dark": {...}}
    accent_css("#0072E9")               the CSS that puts them on the page (themes/context.py)
    is_hex("#0072e9")                   whether a value is a colour this module takes
"""

from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Final

HEX: Final = re.compile(r"^#[0-9a-fA-F]{6}$")
# The surfaces accent text must read on, light and dark (the dashboard theme's --bg and --bg-sub), and its darkest
# text (the label on a light accent button).
LIGHT_SURFACES: Final = ("#FFFFFF", "#F4F7FA")
DARK_SURFACES: Final = ("#111113", "#18181B")
DARK_TEXT: Final = "#1A2C44"
AA: Final = 4.5
# The OKLCH lightness a chart series may have, light and dark mode (the dataviz method's bands, kept clear of their
# edges so the first series also reads at 3:1 on the surfaces).
CHART_BANDS: Final = {"light": (0.45, 0.72), "dark": (0.60, 0.68)}
# How far apart two chart series must be (OKLab ΔE × 100 in normal vision: the dataviz method's floor for neighbours).
SERIES_FLOOR: Final = 15
# A ready-made choice in the pickers: (name, colour).
PRESETS: Final = (
    ("Cobalt", "#314EF4"),
    ("Blue", "#0072E9"),
    ("Teal", "#0E7C86"),
    ("Green", "#217005"),
    ("Orange", "#CC4B00"),
    ("Red", "#C0123C"),
    ("Magenta", "#B70094"),
    ("Purple", "#9333EA"),
    ("Slate", "#3C4F69"),
)
# Unfold's primary steps (its markup's bg-primary-600 ...) and the lightness each gets, light to dark.
STEPS: Final = {
    "50": 0.977,
    "100": 0.946,
    "200": 0.902,
    "300": 0.827,
    "400": 0.714,
    "500": 0.627,
    "600": 0.558,
    "700": 0.496,
    "800": 0.438,
    "900": 0.381,
    "950": 0.291,
}


def is_hex(value: object) -> bool:
    return isinstance(value, str) and bool(HEX.match(value))


# --- sRGB <-> OKLCH (Björn Ottosson's OKLab) -------------------------------------------------------------------


def _rgb(hex_value: str) -> tuple[float, float, float]:
    value = hex_value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(min(1.0, max(0.0, c)) * 255):02X}" for c in rgb)


def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gamma(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def to_oklch(hex_value: str) -> tuple[float, float, float]:
    r, g, b = (_linear(c) for c in _rgb(hex_value))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    lightness = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b2 = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return lightness, math.hypot(a, b2), math.degrees(math.atan2(b2, a)) % 360


def _from_oklch(lightness: float, chroma: float, hue: float) -> tuple[float, float, float]:
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    l_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    r = 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_
    g = -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_
    b3 = -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_
    return r, g, b3


def from_oklch(lightness: float, chroma: float, hue: float) -> str:
    """The colour, its chroma lowered until it fits sRGB (the hue and lightness stay)."""
    lightness = min(1.0, max(0.0, lightness))
    for _ in range(40):
        linear = _from_oklch(lightness, chroma, hue)
        if all(-0.0005 <= c <= 1.0005 for c in linear):
            return _hex(tuple(_gamma(min(1.0, max(0.0, c))) for c in linear))  # type: ignore[arg-type]
        chroma *= 0.92
    return _hex(tuple(_gamma(min(1.0, max(0.0, c))) for c in _from_oklch(lightness, 0, hue)))  # type: ignore[arg-type]


# --- contrast ----------------------------------------------------------------------------------------------------


def luminance(hex_value: str) -> float:
    r, g, b = (_linear(c) for c in _rgb(hex_value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: str, other: str) -> float:
    high, low = sorted((luminance(one), luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _readable(hex_value: str, surfaces: tuple[str, ...], *, darker: bool) -> str:
    """The colour, made darker (or lighter) in steps until it reads at 4.5:1 on every surface."""
    lightness, chroma, hue = to_oklch(hex_value)
    candidate = hex_value
    for _ in range(60):
        if all(contrast(candidate, surface) >= AA for surface in surfaces):
            return candidate
        lightness += -0.01 if darker else 0.01
        candidate = from_oklch(lightness, chroma, hue)
    return DARK_TEXT if darker else "#FFFFFF"


def _series(hex_value: str, mode: str) -> str:
    """The colour as a chart series: its lightness moved into the mode's band, hue and chroma kept."""
    lightness, chroma, hue = to_oklch(hex_value)
    low, high = CHART_BANDS[mode]
    if low <= lightness <= high:
        return hex_value
    return from_oklch(min(max(lightness, low), high), chroma, hue)


def distance(one: str, other: str) -> float:
    """How different two colours look: OKLab ΔE × 100 (the dataviz method's measure)."""
    (l1, c1, h1), (l2, c2, h2) = to_oklch(one), to_oklch(other)
    first = (l1, c1 * math.cos(math.radians(h1)), c1 * math.sin(math.radians(h1)))
    second = (l2, c2 * math.cos(math.radians(h2)), c2 * math.sin(math.radians(h2)))
    return 100 * math.dist(first, second)


def series_swap(series: str, theirs: tuple[str, ...]) -> dict[str, str]:
    """When the accent's chart series looks like one of the theme's other series, that one takes the accent's former
    colour (the theme's own first series), so no two series look alike: {"chart-3": "#314EF4"}, or {} when nothing
    is close, the theme lists no series, or the former colour is close to the accent too."""
    if not theirs or distance(series, theirs[0]) < SERIES_FLOOR:
        return {}
    close = [(distance(series, value), slot) for slot, value in enumerate(theirs[1:], start=2)]
    nearest = min(close, default=(SERIES_FLOOR, 0))
    return {f"chart-{nearest[1]}": theirs[0]} if nearest[0] < SERIES_FLOOR else {}


def _rgba(hex_value: str, alpha: float) -> str:
    r, g, b = (round(c * 255) for c in _rgb(hex_value))
    return f"rgba({r}, {g}, {b}, {alpha})"


# --- the tokens --------------------------------------------------------------------------------------------------


def _button(hex_value: str) -> tuple[str, str]:
    """The accent button's colour and its label's: white or the darkest text, whichever reads at 4.5:1; when
    neither does (a mid-light colour such as #FF0000), the colour is darkened, hue kept, until white reads."""
    if contrast(hex_value, "#FFFFFF") >= AA:
        return hex_value, "#FFFFFF"
    if contrast(hex_value, DARK_TEXT) >= AA:
        return hex_value, DARK_TEXT
    return _readable(hex_value, ("#FFFFFF",), darker=True), "#FFFFFF"


@lru_cache(maxsize=64)
def accent_tokens(hex_value: str) -> dict[str, dict[str, str]]:
    """The accent tokens for light and dark mode (the names of themes/*/tokens.css), plus Unfold's primary steps."""
    if not is_hex(hex_value):
        msg = f"{hex_value!r} is not a #RRGGBB colour."
        raise ValueError(msg)
    base, on_primary = _button(hex_value.upper())
    lightness, chroma, hue = to_oklch(base)
    light_text = _readable(base, LIGHT_SURFACES, darker=True)
    light = {
        "primary": base,
        "primary-hover": from_oklch(lightness - 0.05, chroma, hue),
        "primary-pressed": from_oklch(lightness - 0.09, chroma, hue),
        "primary-text": light_text,
        "primary-soft": from_oklch(0.975, min(chroma, 0.03), hue),
        "on-primary": on_primary,
        "brand-bg": from_oklch(0.94, min(chroma, 0.06), hue),
        "brand-fg": _readable(light_text, (from_oklch(0.94, min(chroma, 0.06), hue),), darker=True),
        "brand-border": from_oklch(0.88, min(chroma, 0.09), hue),
        "focus": f"0 0 0 4px {_rgba(base, 0.28)}",
        "ring-primary": f"0 0 0 1px {base}, 0 1px 1px rgba(16, 17, 26, 0.24)",
        "term-sel": _rgba(base, 0.18),
        "term-focus": base,
        "chart-1": _series(base, "light"),
    }
    dark_button = base if contrast(base, DARK_SURFACES[0]) >= 3 else from_oklch(max(lightness, 0.62), chroma, hue)
    dark_text = _readable(from_oklch(max(lightness, 0.72), chroma, hue), DARK_SURFACES, darker=False)
    dark = {
        "primary": dark_button,
        "primary-hover": from_oklch(to_oklch(dark_button)[0] + 0.05, chroma, hue),
        "primary-pressed": from_oklch(to_oklch(dark_button)[0] - 0.04, chroma, hue),
        "primary-text": dark_text,
        "primary-soft": from_oklch(0.27, min(chroma, 0.07), hue),
        "on-primary": "#FFFFFF" if contrast(dark_button, "#FFFFFF") >= AA else DARK_TEXT,
        "brand-bg": from_oklch(0.3, min(chroma, 0.08), hue),
        "brand-fg": dark_text,
        "brand-border": from_oklch(0.4, min(chroma, 0.1), hue),
        "focus": f"0 0 0 4px {_rgba(dark_text, 0.35)}",
        "ring-primary": f"0 0 0 1px {from_oklch(to_oklch(dark_button)[0] + 0.05, chroma, hue)}, 0 1px 1px rgba(0, 0, 0, 0.3)",
        "term-sel": _rgba(dark_text, 0.34),
        "term-focus": dark_text,
        "chart-1": _series(base, "dark"),
    }
    steps = {step: from_oklch(target, chroma * (0.35 if target > 0.9 else 1), hue) for step, target in STEPS.items()}
    return {"light": light, "dark": dark, "steps": steps}


@lru_cache(maxsize=64)
def accent_css(hex_value: str, series: tuple[tuple[str, ...], tuple[str, ...]] = ((), ())) -> str:
    """The accent's tokens as CSS: on a page with data-accent, more specific than any theme's own tokens. `series`
    is the theme's chart-1 ... chart-6, light and dark: one too close to the accent's series swaps (series_swap)."""
    tokens = accent_tokens(hex_value)
    unfold_steps = "".join(f"--color-primary-{step}:{value};" for step, value in tokens["steps"].items())
    light_tokens = {**tokens["light"], **series_swap(tokens["light"]["chart-1"], series[0])}
    dark_tokens = {**tokens["dark"], **series_swap(tokens["dark"]["chart-1"], series[1])}
    light = "".join(f"--{name}:{value};" for name, value in light_tokens.items())
    dark = "".join(f"--{name}:{value};" for name, value in dark_tokens.items())
    return (
        f":root[data-theme][data-accent]{{{light}{unfold_steps}}}"
        f":root[data-theme][data-accent].dark{{{dark}}}"
    )
