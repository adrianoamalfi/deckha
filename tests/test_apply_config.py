"""A configuration saved in the editor reaches the running deck, without a restart."""

import asyncio
import io
from dataclasses import replace

from PIL import Image

from conftest import wait_until
from deckha.bridge.config import KeyBinding
from deckha.bridge.core import CodePanel
from test_bridge import Rig, toggle


def changed(r: Rig, **settings):
    return replace(r.bridge.config, **settings)


async def test_a_new_key_appears_and_works(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.desk")}) as r:
        await r.shows(0, "off")
        r.bridge.apply_config(changed(r, keys={0: toggle("light.desk"), 3: toggle("scene.movie")}))
        await r.shows(3, "neutral")
        r.deck.press_key(3)
        await wait_until(lambda: fake_ha.calls)
        assert fake_ha.calls[0][:2] == ("scene", "turn_on")


async def test_a_removed_key_goes_dark_and_does_nothing(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.desk"), 1: toggle("scene.movie")}) as r:
        await r.shows(1, "neutral")
        r.bridge.apply_config(changed(r, keys={0: toggle("light.desk")}))
        await wait_until(lambda: 1 not in r.bridge.views)
        await wait_until(
            lambda: Image.open(io.BytesIO(r.deck.images[1])).convert("RGB").getbbox() is None
        )
        r.deck.press_key(1)
        await asyncio.sleep(0.05)
        assert fake_ha.calls == []


async def test_brightness_follows(fake_ha):
    async with Rig(fake_ha, {}) as r:
        r.bridge.apply_config(changed(r, brightness=25))
        await wait_until(lambda: r.deck.brightness == 25)


async def test_a_key_being_held_does_not_act_after_a_change(fake_ha):
    held = KeyBinding(tap={"entity": "light.desk"}, hold=True)
    async with Rig(fake_ha, {0: held}, hold_seconds=0.1) as r:
        await r.shows(0, "off")
        r.deck.press_key(0)
        await r.shows(0, "hold")
        r.bridge.apply_config(changed(r, keys={0: toggle("scene.movie")}))
        await asyncio.sleep(0.2)
        assert fake_ha.calls == []
        await r.shows(0, "neutral")


async def test_the_preview_is_the_picture_the_deck_gets(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.desk")}) as r:
        await r.shows(0, "off")
        assert r.bridge.preview(r.bridge.config.keys[0]) == r.deck.images[0]
        assert r.bridge.preview(r.bridge.config.keys[0]) == r.bridge.picture(0)


async def test_the_code_is_shown_on_the_wide_window_then_removed(fake_ha):
    async with Rig(fake_ha, {}) as r:
        r.bridge.show_code("482913", 0.15)
        await wait_until(lambda: r.deck.window is not None)
        assert r.bridge.panel == CodePanel("482913")
        await wait_until(lambda: r.deck.window is None)


async def test_a_knob_still_gives_feedback_while_the_code_is_up(fake_ha):
    dial = KeyBinding(rotate={"entity": "light.desk"}, label="desk")
    async with Rig(fake_ha, {}, panel_seconds=0.1) as r:
        r.bridge.apply_config(changed(r, dials={0: dial}))
        r.bridge.show_code("482913", 2)
        await wait_until(lambda: r.bridge.panel == CodePanel("482913"))
        r.deck.rotate_dial(0, 1)
        await wait_until(lambda: getattr(r.bridge.panel, "label", None) == "desk")
        await wait_until(lambda: r.bridge.panel == CodePanel("482913"))
        r.bridge.hide_code()
        await wait_until(lambda: r.bridge.panel is None)


async def test_the_code_does_not_stay_on_the_deck_after_stopping(fake_ha):
    async with Rig(fake_ha, {}) as r:
        r.bridge.show_code("482913", 60)
        await wait_until(lambda: r.deck.window is not None)
    assert r.deck.window is None
