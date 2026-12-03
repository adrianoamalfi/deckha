"""Long names take two lines instead of being cut short."""

import io

import pytest
from PIL import Image, ImageChops

from deckha.renderer import tokens
from deckha.renderer.render import KeyRenderer, label_lines

WIDTH = tokens.KEY_SIZE - 2 * tokens.MARGIN


def lines(text, width=WIDTH):
    return label_lines(text, width, tokens.LABEL_SIZE, tokens.LABEL_MIN_SIZE)[0]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Kitchen", ["Kitchen"]),
        ("  Desk   Lamp ", ["Desk Lamp"]),
        ("Bedroom Ceiling Light", ["Bedroom", "Ceiling Light"]),
        ("", []),
    ],
)
def test_a_label_takes_a_second_line_only_when_it_has_to(text, expected):
    assert lines(text) == expected


def test_what_does_not_fit_two_lines_is_shortened():
    first, second = lines("Upstairs Dressingtable Lefthand Lamp")
    assert first == "Upstairs"
    assert second.startswith("Dressingtable") and second.endswith("…")


def test_a_single_long_word_stays_on_one_line():
    assert lines("Antidisestablishmentarianism")[0].endswith("…")
    assert len(lines("Antidisestablishmentarianism")) == 1


def changed_area(first: bytes, second: bytes):
    a, b = (Image.open(io.BytesIO(png)).convert("RGB") for png in (first, second))
    return ImageChops.difference(a, b).getbbox()


@pytest.mark.parametrize("view", ["on", "off", "error", "pending"])
def test_two_lines_stay_inside_the_key(view):
    renderer = KeyRenderer()
    long = renderer.render_key("Bedroom Ceiling Light", view, "light")
    other = renderer.render_key("Bedroom Ceiling Spots", view, "light")
    left, top, right, bottom = changed_area(long, other)
    assert left >= tokens.MARGIN and right <= tokens.KEY_SIZE - tokens.MARGIN
    assert top >= 150 and bottom <= tokens.KEY_SIZE - 6


def test_two_lines_on_an_instrument_key_stay_above_the_bar():
    renderer = KeyRenderer()
    faces = [
        renderer.render_gauge(f"Bedroom {word}", "climate", "21.5°", 0.5, True)
        for word in ("Radiator", "Conditioner")
    ]
    _, top, _, bottom = changed_area(*faces)
    assert top >= 104 and bottom < 168  # below the value, above the bar


def test_two_lines_on_a_held_key_stay_inside_the_frame():
    renderer = KeyRenderer()
    faces = [renderer.render_hold(f"Bedroom {w}", 0.5) for w in ("Radiator", "Thermostat")]
    left, _, right, bottom = changed_area(*faces)
    assert left >= 16 and right <= 180 and bottom <= 180
