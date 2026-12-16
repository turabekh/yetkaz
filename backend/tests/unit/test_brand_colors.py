import pytest

from app.core.branding.colors import (
    DARK_GROUND,
    DARK_SURFACE,
    WHITE,
    contrast,
    derive_colors,
    primary_color_problem,
)
from app.core.branding.service import Brand, manifest
from app.core.settings.errors import InvalidType, OutOfRange
from app.core.settings.registry import REGISTRY
from app.core.settings.service import coerce

TODAY_DARK = {"primary": "#43C295", "press": "#38AC83", "tint": "#173A2E"}


def channel_distance(first: str, second: str) -> int:
    return max(abs(int(first[i : i + 2], 16) - int(second[i : i + 2], 16)) for i in (1, 3, 5))


def test_default_green_derives_the_exact_palette():
    colors = derive_colors("#0B6E4F")
    assert colors.primary == "#0B6E4F"
    assert colors.primary_press == "#0A6146"
    assert colors.primary_tint == "#E7F0ED"
    assert colors.primary_dark == "#43C29A"
    assert colors.primary_dark_press == "#38AC88"
    assert colors.primary_dark_tint == "#19392F"


def test_default_green_dark_palette_is_close_to_todays_tokens():
    colors = derive_colors("#0B6E4F")
    assert channel_distance(colors.primary_dark, TODAY_DARK["primary"]) <= 6
    assert channel_distance(colors.primary_dark_press, TODAY_DARK["press"]) <= 6
    assert channel_distance(colors.primary_dark_tint, TODAY_DARK["tint"]) <= 6


@pytest.mark.parametrize(
    "primary", ["#0B6E4F", "#1D4ED8", "#B91C1C", "#000000", "#7C3AED", "#5B21B6", "#0F172A"]
)
def test_dark_primary_is_readable_on_dark_surfaces_for_any_accepted_colour(primary):
    assert primary_color_problem(primary) is None
    colors = derive_colors(primary)
    assert contrast(colors.primary_dark, DARK_SURFACE) >= 4.5
    assert contrast(colors.primary_dark, DARK_GROUND) >= 4.5
    assert contrast(colors.primary, WHITE) >= 4.5
    assert contrast(colors.primary_press, WHITE) >= contrast(colors.primary, WHITE)
    assert contrast(colors.primary_tint, WHITE) < 1.3


@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ("#0B6E4F", None),
        ("#0b6e4f", None),
        ("#FFFFFF", "too_light"),
        ("#43C295", "too_light"),
        ("#FFD400", "too_light"),
        ("0B6E4F", "invalid"),
        ("#0B6E4", "invalid"),
        ("#0B6E4FAA", "invalid"),
        ("#GGGGGG", "invalid"),
        ("green", "invalid"),
        ("", "invalid"),
    ],
)
def test_primary_colour_must_be_six_digit_hex_with_contrast_on_white(value, problem):
    assert primary_color_problem(value) == problem


def test_contrast_of_black_on_white_is_twenty_one():
    assert round(contrast("#000000", WHITE), 2) == 21.0


def test_generic_settings_route_cannot_store_a_bad_brand_colour_or_long_short_name():
    with pytest.raises(InvalidType):
        coerce(REGISTRY["brand.primary_color"], "#FFFFFF")
    with pytest.raises(InvalidType):
        coerce(REGISTRY["brand.primary_color"], "red")
    assert coerce(REGISTRY["brand.primary_color"], "#0b6e4f") == "#0B6E4F"
    with pytest.raises(OutOfRange):
        coerce(REGISTRY["brand.short_name"], "x" * 13)
    with pytest.raises(OutOfRange):
        coerce(REGISTRY["brand.tagline_uz"], "x" * 81)


def test_manifest_uses_the_logo_when_present_and_stock_icons_otherwise():
    colors = derive_colors("#0B6E4F")
    plain = Brand("Shop", "Shop", "Tez", "", colors, None, 0, "v")
    stock = manifest(plain)
    assert [i["src"] for i in stock["icons"]] == [
        "/icons/icon-192x192.png",
        "/icons/icon-512x512.png",
        "/icons/icon-maskable-512x512.png",
    ]
    assert stock["theme_color"] == "#0B6E4F"
    assert stock["background_color"] == "#F3F5F2"
    logo = {s: f"/api/files/brand/{s}?v=3" for s in (64, 192, 512)}
    branded = manifest(Brand("Shop", "Shop", "Tez", "", colors, logo, 3, "v"))
    assert branded["icons"] == [
        {
            "src": "/api/files/brand/192?v=3",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/api/files/brand/512?v=3",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any",
        },
    ]
