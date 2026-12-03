"""Hiding and ordering the state word, the icon and the label of a key."""

import io

import pytest
from PIL import Image, ImageChops

from deckha.bridge.config import BridgeConfig
from deckha.renderer import tokens
from deckha.renderer.render import KeyRenderer

BASE = "home_assistant:\n  url: http://ha.local:8123\n  token: t\n"


@pytest.fixture(scope="module")
def renderer():
    return KeyRenderer()


def load(tmp_path, text):
    path = tmp_path / "keys.yaml"
    path.write_text(BASE + text, encoding="utf-8")
    return BridgeConfig.load(path)


def key(tmp_path, settings):
    return load(tmp_path, f"keys:\n  0_0:\n    tap: {{entity: light.a}}\n{settings}").keys[0]


def test_a_key_shows_everything_by_default(tmp_path):
    binding = key(tmp_path, "")
    assert (binding.hide, binding.order) == ((), ())


def test_hidden_parts_and_order_are_read(tmp_path):
    binding = key(tmp_path, "    hide: [state]\n    order: [label, icon, state]\n")
    assert binding.hide == ("state",)
    assert binding.order == ("label", "icon", "state")


def test_the_usual_order_is_the_same_as_none(tmp_path):
    assert key(tmp_path, "    order: [state, icon, label]\n").order == ()


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ("    hide: state\n", "hide: expected a list"),
        ("    hide: [word]\n", "hide: expected a list"),
        ("    hide: [icon, icon]\n", "hide: expected a list"),
        ("    hide: [state, icon, label]\n", "leave at least one"),
        ("    order: [icon, label]\n", "order: write each of"),
        ("    order: [icon, icon, label]\n", "order: write each of"),
    ],
)
def test_wrong_parts_are_refused(tmp_path, settings, message):
    with pytest.raises(ValueError, match=message):
        key(tmp_path, settings)


def test_buttons_and_dials_have_no_parts(tmp_path):
    with pytest.raises(ValueError, match="not a known setting"):
        load(tmp_path, "buttons:\n  0:\n    tap: {entity: light.a}\n    hide: [label]\n")


def picture(data):
    return Image.open(io.BytesIO(data)).convert("RGB")


def drawn(renderer, **face):
    face = {"label": "Desk", "view": "off", "domain": "light"} | face
    return picture(renderer.render_key(**face))


def ink(image, background=tokens.BG):
    """The box of everything that is not background."""
    return ImageChops.difference(image, Image.new("RGB", image.size, background)).getbbox()


def band(image, top, bottom, background=tokens.BG):
    return ink(image.crop((0, top, 196, bottom)), background)


def test_without_a_label_the_bottom_of_the_key_is_not_the_label(renderer):
    whole = drawn(renderer)
    assert drawn(renderer, hide=("label",)).tobytes() != whole.tobytes()
    assert (
        drawn(renderer, hide=("label",), label="Desk").tobytes()
        == drawn(renderer, hide=("label",), label="Something else").tobytes()
    )


def test_a_hidden_state_word_leaves_on_and_percentage_alike(renderer):
    face = {"view": "on", "hide": ("state",)}
    assert (
        drawn(renderer, value=40, **face).tobytes() == drawn(renderer, value=80, **face).tobytes()
    )


@pytest.mark.parametrize(
    "view", ["pending", "error", "unavailable", "missing", "offline", "starting"]
)
def test_warnings_are_shown_even_with_the_state_hidden(renderer, view):
    assert (
        drawn(renderer, view=view, hide=("state",)).tobytes()
        == drawn(renderer, view=view).tobytes()
    )


def test_a_hidden_icon_is_not_drawn(renderer):
    one = drawn(renderer, hide=("icon",), icon="mdi:sofa")
    assert one.tobytes() == drawn(renderer, hide=("icon",), icon="mdi:flash").tobytes()


def test_an_icon_alone_is_larger_and_centred(renderer):
    image = drawn(renderer, hide=("state", "label"))
    left, top, right, bottom = ink(image)
    assert bottom - top > 80  # at the usual size it is at most 88, outline included
    assert right - left > 55
    assert abs((top + bottom) / 2 - 98) <= 8


def test_the_order_moves_the_parts(renderer):
    face = {"hide": (), "order": ("icon", "state", "label")}
    moved = drawn(renderer, **face)
    # the icon, taller than a line of text, now starts at the top
    top = ink(moved)[1]
    assert top < 24
    assert moved.tobytes() != drawn(renderer).tobytes()
    # the state word is still there between icon and label
    assert moved.tobytes() != drawn(renderer, view="on", **face).tobytes()


def test_a_long_label_still_fits_when_moved_to_the_top(renderer):
    image = drawn(
        renderer,
        label="Living room ceiling lamp",
        order=("label", "icon", "state"),
        opens=True,
    )
    left, _, right, _ = ink(image)
    assert left >= tokens.MARGIN - 2
    assert right <= 196 - tokens.MARGIN + 2


def gauge(renderer, **face):
    face = {
        "label": "Desk",
        "domain": "light",
        "value": "40%",
        "fraction": 0.4,
        "active": True,
    } | face
    return picture(renderer.render_gauge(**face))


def test_a_gauge_hides_its_value_but_keeps_the_bar(renderer):
    hidden = gauge(renderer, hide=("state",))
    assert hidden.tobytes() == gauge(renderer, hide=("state",), value="90%").tobytes()
    assert band(hidden, 166, 186, tokens.GAUGE_ON_BG)


def test_a_gauge_hides_label_and_icon(renderer):
    assert (
        gauge(renderer, hide=("label",)).tobytes()
        == gauge(renderer, hide=("label",), label="Other").tobytes()
    )
    assert (
        gauge(renderer, hide=("icon",), icon="mdi:sofa").tobytes()
        == gauge(renderer, hide=("icon",), icon="mdi:flash").tobytes()
    )


def test_a_gauge_follows_the_order(renderer):
    assert gauge(renderer, order=("label", "state", "icon")).tobytes() != gauge(renderer).tobytes()


def test_the_off_tag_of_a_gauge_without_icon_does_not_cover_the_value(renderer):
    face = {"active": False, "hide": ("icon",), "value": "20.5°", "fraction": 0.5}
    tagged = gauge(renderer, domain="climate", **face)
    plain = gauge(renderer, domain="climate", **(face | {"value": "OFF"}))
    # right of the value the tag stands alone, over background
    column = tagged.crop((118, 20, 122, 80))
    assert ImageChops.difference(column, Image.new("RGB", column.size, tokens.BG)).getbbox() is None
    assert plain.tobytes() != tagged.tobytes()
