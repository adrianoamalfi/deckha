"""The corner that tells, before pressing, that a key has to be held."""

import io

import pytest
from PIL import Image, ImageChops

from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.renderer import tokens
from deckha.renderer.render import KeyRenderer

BASE = "home_assistant:\n  url: http://ha.local:8123\n  token: t\n"
CORNER = (tokens.KEY_SIZE - tokens.HOLD_MARK_SIZE, 0, tokens.KEY_SIZE, tokens.HOLD_MARK_SIZE)


@pytest.fixture(scope="module")
def renderer():
    return KeyRenderer()


def changed(first, second):
    one, other = (Image.open(io.BytesIO(data)).convert("RGB") for data in (first, second))
    return ImageChops.difference(one, other).getbbox()


def inside(box):
    return box[0] >= CORNER[0] and box[3] <= CORNER[3]


@pytest.mark.parametrize("view", ["neutral", "on", "off", "pending", "offline", "unavailable"])
def test_a_guarded_key_differs_only_in_the_corner(renderer, view):
    plain = renderer.render_key("Gate", view, "cover")
    guarded = renderer.render_key("Gate", view, "cover", guarded=True)
    box = changed(plain, guarded)
    assert box and inside(box)


@pytest.mark.parametrize("active", [True, False])
def test_a_guarded_gauge_differs_only_in_the_corner(renderer, active):
    plain = renderer.render_gauge("Gate", "cover", "40%", 0.4, active)
    guarded = renderer.render_gauge("Gate", "cover", "40%", 0.4, active, guarded=True)
    box = changed(plain, guarded)
    assert box and inside(box)


def test_the_corner_stands_out_on_a_lit_key(renderer):
    picture = renderer.render_key("Gate", "on", "cover", guarded=True)
    image = Image.open(io.BytesIO(picture)).convert("RGB")
    assert image.getpixel((tokens.KEY_SIZE - 3, 2)) == tokens.INK


def bridge(tmp_path, settings):
    path = tmp_path / "keys.yaml"
    path.write_text(f"{BASE}keys:\n  0_0:\n    tap: {{entity: light.a}}\n{settings}")
    return DeckBridge(BridgeConfig.load(path), deck=FakeDeck())


def test_only_a_held_key_is_marked(tmp_path):
    for settings, marked in (("", False), ("    hold: true\n", True)):
        made = bridge(tmp_path, settings)
        assert made._look(0, made.config.keys[0]).guarded is marked
