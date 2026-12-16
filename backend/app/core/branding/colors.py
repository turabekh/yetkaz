import colorsys
import re
from dataclasses import dataclass

HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
WHITE = "#FFFFFF"
BLACK = "#000000"
DARK_GROUND = "#0F1714"
DARK_SURFACE = "#18231F"
MIN_CONTRAST = 4.5
PRESS_DARKEN = 0.12
TINT_TOWARD_WHITE = 0.9
DARK_SATURATION = 0.62
DARK_LIGHTNESS = 0.512
DARK_PRESS_LIGHTNESS = 0.875
DARK_TINT_TOWARD_GROUND = 0.8
LIGHTNESS_STEP = 0.01
MAX_LIGHTNESS = 0.95

Rgb = tuple[int, int, int]


def is_hex_color(value: str) -> bool:
    return bool(HEX_COLOR.fullmatch(value))


def to_rgb(color: str) -> Rgb:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def to_hex(rgb: Rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, c)) for c in rgb))


def channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    r, g, b = to_rgb(color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(first: str, second: str) -> float:
    a, b = luminance(first), luminance(second)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def mix(color: str, target: str, amount: float) -> str:
    a, b = to_rgb(color), to_rgb(target)
    return to_hex(
        (
            round(a[0] + (b[0] - a[0]) * amount),
            round(a[1] + (b[1] - a[1]) * amount),
            round(a[2] + (b[2] - a[2]) * amount),
        )
    )


def from_hls(hue: float, lightness: float, saturation: float) -> str:
    r, g, b = colorsys.hls_to_rgb(hue, lightness, saturation)
    return to_hex((round(r * 255), round(g * 255), round(b * 255)))


def primary_color_problem(value: str) -> str | None:
    if not is_hex_color(value):
        return "invalid"
    if contrast(value, WHITE) < MIN_CONTRAST:
        return "too_light"
    return None


@dataclass(frozen=True)
class BrandColors:
    primary: str
    primary_press: str
    primary_tint: str
    primary_dark: str
    primary_dark_press: str
    primary_dark_tint: str


def dark_primary(primary: str) -> tuple[str, float, float, float]:
    r, g, b = to_rgb(primary)
    hue, _, saturation = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    saturation *= DARK_SATURATION
    lightness = DARK_LIGHTNESS
    color = from_hls(hue, lightness, saturation)
    while contrast(color, DARK_SURFACE) < MIN_CONTRAST and lightness < MAX_LIGHTNESS:
        lightness += LIGHTNESS_STEP
        color = from_hls(hue, lightness, saturation)
    return color, hue, lightness, saturation


def derive_colors(primary: str) -> BrandColors:
    base = to_hex(to_rgb(primary))
    dark, hue, lightness, saturation = dark_primary(base)
    return BrandColors(
        primary=base,
        primary_press=mix(base, BLACK, PRESS_DARKEN),
        primary_tint=mix(base, WHITE, TINT_TOWARD_WHITE),
        primary_dark=dark,
        primary_dark_press=from_hls(hue, lightness * DARK_PRESS_LIGHTNESS, saturation),
        primary_dark_tint=mix(dark, DARK_GROUND, DARK_TINT_TOWARD_GROUND),
    )
