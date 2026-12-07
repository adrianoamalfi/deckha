"""The visual language: icons, words, layout limits and reference images."""

import io
import os
from importlib import resources
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat

from deckha.bridge.window import Reading
from deckha.renderer import icons, tokens
from deckha.renderer.render import KeyRenderer

REFERENCE = Path(__file__).parent / "reference" / "keys.png"
VIEWS = ["on", "off", "neutral", "pending", "error", "unavailable", "missing", "offline"]


@pytest.fixture(scope="module")
def renderer():
    return KeyRenderer()


def picture(renderer, **face) -> Image.Image:
    return Image.open(io.BytesIO(renderer.render_key(**face))).convert("RGB")


@pytest.mark.parametrize(
    ("domain", "view", "configured", "entity", "expected"),
    [
        ("light", "on", None, None, "lightbulb"),
        ("light", "off", None, None, "lightbulb-outline"),
        ("light", "unavailable", None, None, "lightbulb-off-outline"),
        ("scene", "neutral", None, None, "palette"),
        ("light", "off", "mdi:sofa", "mdi:desk-lamp", "sofa"),
        ("light", "on", None, "mdi:desk-lamp", "desk-lamp"),
        ("light", "on", None, "hue:bulb", "lightbulb"),
        ("light", "offline", "mdi:sofa", None, "lan-disconnect"),
        ("light", "pending", "mdi:sofa", None, "timer-sand"),
        ("light", "error", "mdi:sofa", None, "alert-circle"),
        ("light", "missing", "mdi:sofa", None, "help-box-outline"),
        ("made_up", "on", None, None, "toggle-switch"),
    ],
)
def test_icon_choice(domain, view, configured, entity, expected):
    assert icons.choose(domain, view, configured, entity) == expected


def test_every_default_icon_exists_in_the_bundled_set():
    assert [name for name in icons.default_names() if not icons.exists(name)] == []


@pytest.mark.parametrize(
    ("domain", "view", "value", "word"),
    [
        ("light", "on", None, "ON"),
        ("light", "on", 60, "60%"),
        ("cover", "on", None, "OPEN"),
        ("cover", "off", None, "CLOSED"),
        ("lock", "on", None, "UNLOCKED"),
        ("lock", "off", None, "LOCKED"),
        ("scene", "neutral", None, ""),
        ("light", "pending", None, "WAIT"),
    ],
)
def test_state_word(domain, view, value, word):
    assert tokens.word(domain, view, value) == word


def test_an_on_key_is_filled(renderer):
    assert picture(renderer, view="on", domain="light").getpixel((2, 2)) == tokens.ON
    assert picture(renderer, view="off", domain="light").getpixel((2, 2)) == tokens.BG


@pytest.mark.parametrize("view", ["on", "off", "error"])
def test_a_long_label_stays_inside_the_margins(renderer, view):
    long = "Large ground floor lighting in the living room"
    with_label = picture(renderer, label=long, view=view, domain="light")
    without = picture(renderer, view=view, domain="light")
    changed = ImageChops.difference(with_label, without).getbbox()
    assert changed and changed[0] >= tokens.MARGIN and changed[2] <= 196 - tokens.MARGIN


@pytest.mark.parametrize(
    ("foreground", "background", "minimum"),
    [
        ("TEXT", "BG", 4.5),
        ("DIM", "BG", 4.5),
        ("INK", "ON", 4.5),
        ("PENDING", "BG", 4.5),
        ("ERROR", "BG", 4.5),
    ],
)
def test_colour_contrast(foreground, background, minimum):
    def luminance(colour):
        linear = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            for c in (channel / 255 for channel in colour)
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    low, high = sorted(
        (luminance(getattr(tokens, foreground)), luminance(getattr(tokens, background)))
    )
    assert (high + 0.05) / (low + 0.05) >= minimum


def test_an_image_file_can_be_used_as_icon(renderer, tmp_path):
    Image.new("RGBA", (32, 32), (0, 255, 0, 255)).save(tmp_path / "green.png")
    image = picture(KeyRenderer(icons_dir=tmp_path), view="off", domain="light", icon="green.png")
    assert image.getpixel((98, 94)) == (0, 255, 0)


def test_a_broken_icon_file_falls_back_to_the_domain_icon(renderer):
    broken = renderer.render_key(view="off", domain="light", icon="/nowhere.png")
    assert broken == renderer.render_key(view="off", domain="light")


def test_assets_ship_with_their_licences():
    assets = resources.files("deckha") / "assets"
    for name in ("Inter.ttf", "Inter-OFL.txt", "materialdesignicons.ttf",
                 "materialdesignicons.json", "MaterialDesignIcons-LICENSE.txt"):  # fmt: skip
        assert (assets / name).is_file(), name


def reference_sheet(renderer) -> Image.Image:
    rows = [
        ("Table", "light", 60),
        ("Living room blinds", "cover", None),
    ]
    sheet = Image.new("RGB", (len(VIEWS) * 200, len(rows) * 200), (90, 90, 90))
    for y, (label, domain, value) in enumerate(rows):
        for x, view in enumerate(VIEWS):
            face = picture(renderer, label=label, view=view, domain=domain, value=value)
            sheet.paste(face, (x * 200 + 2, y * 200 + 2))
    return sheet


def test_keys_look_like_the_reference(renderer):
    sheet = reference_sheet(renderer)
    if os.environ.get("DECKHA_UPDATE_REFERENCES"):
        REFERENCE.parent.mkdir(exist_ok=True)
        sheet.save(REFERENCE)
    expected = Image.open(REFERENCE).convert("RGB")
    assert sheet.size == expected.size
    difference = ImageStat.Stat(ImageChops.difference(sheet, expected)).rms
    assert max(difference) < 2.0, "run with DECKHA_UPDATE_REFERENCES=1 and review the new sheet"


def test_a_name_with_line_breaks_is_drawn_on_one_line(renderer):
    assert renderer.render_key(label="Desk\nlamp") == renderer.render_key(label="Desk lamp")


@pytest.mark.parametrize("status", ["", "pending", "error", "offline", "unavailable", "missing"])
def test_window_panel_states(renderer, status):
    png = renderer.render_panel(
        label="Ground floor lighting in the living room", domain="light",
        value="40%", fraction=0.4, active=True, status=status,
    )  # fmt: skip
    image = Image.open(io.BytesIO(png))
    assert image.size == (458, 196)


def test_window_panel_states_look_different(renderer):
    panels = {
        renderer.render_panel(
            label="Desk", domain="light", value="40%", fraction=0.4, active=active, status=status
        )  # fmt: skip
        for status, active in [
            ("", True),
            ("", False),
            ("pending", True),
            ("error", True),
            ("offline", True),
        ]
    }
    assert len(panels) == 5


def test_instrument_key_states_differ_without_colour():
    renderer = KeyRenderer()
    faces = [
        renderer.render_gauge("Desk", "climate", "22°", 0.6, True),
        renderer.render_gauge("Desk", "climate", "22°", 0.6, False),
        renderer.render_gauge("Desk", "climate", "22°", 0.6, True, "pending"),
    ]
    grey = [Image.open(io.BytesIO(face)).convert("L") for face in faces]
    assert all(image.size == (196, 196) for image in grey)
    assert len({image.tobytes() for image in grey}) == 3


def window_sheet(renderer) -> Image.Image:
    cover = Image.new("RGB", (tokens.COVER_SIZE, tokens.COVER_SIZE), (40, 70, 150))
    rows = (
        Reading("Indoor", "21.4°", "mdi:thermometer"),
        Reading("Power", "1250 W", "mdi:flash"),
        Reading("Gone", "NOT FOUND", "mdi:gauge", "missing"),
    )
    faces = [
        renderer.render_playing("Song", "Band", 42, 238, False, cover),
        renderer.render_playing("A title far too long for a single line", "Band", 42, 238, True),
        renderer.render_values(rows),
        renderer.render_page_name("Media", 1, 3),
    ]
    sheet = Image.new("RGB", (924, 400), (90, 90, 90))
    for number, face in enumerate(faces):
        image = Image.open(io.BytesIO(face)).convert("RGB")
        sheet.paste(image, (2 + number % 2 * 462, 2 + number // 2 * 200))
    return sheet


def test_the_window_looks_like_the_reference(renderer):
    sheet = window_sheet(renderer)
    reference = REFERENCE.with_name("window.png")
    if os.environ.get("DECKHA_UPDATE_REFERENCES"):
        sheet.save(reference)
    expected = Image.open(reference).convert("RGB")
    assert sheet.size == expected.size
    difference = ImageStat.Stat(ImageChops.difference(sheet, expected)).rms
    assert max(difference) < 2.0, "run with DECKHA_UPDATE_REFERENCES=1 and review the new sheet"


def test_paused_and_playing_differ_without_colour(renderer):
    grey = [
        Image.open(io.BytesIO(renderer.render_playing("Song", "Band", 42, 238, paused))).convert(
            "L"
        )
        for paused in (False, True)
    ]
    assert grey[0].tobytes() != grey[1].tobytes()


def test_the_weather_window_has_the_size_of_the_window_and_shows_what_it_is_given(renderer):
    full = renderer.render_weather(
        "21°", "Partly cloudy", "mdi:weather-partly-cloudy", "62% · 12 km/h"
    )
    bare = renderer.render_weather("", "Exceptional", "mdi:weather-cloudy")
    assert Image.open(io.BytesIO(full)).size == (458, 196)
    assert Image.open(io.BytesIO(bare)).size == (458, 196)
    assert full != bare
    assert full != renderer.render_weather("22°", "Partly cloudy", "mdi:weather-partly-cloudy")
