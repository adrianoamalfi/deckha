"""A touched key takes the knobs: on the deck, with a made-up Home Assistant."""

import asyncio
import io

import pytest
from PIL import Image

from conftest import wait_until
from deckha.bridge.config import HOME
from deckha.bridge.core import KnobsPanel
from deckha.renderer import tokens
from test_pages import Deck

BODY = """
keys:
  0: {tap: {entity: light.desk}, knobs: {0: brightness, 1: color, 2: effect}}
  1: {tap: {entity: fan.room}, knobs: {0: speed, 2: preset}, activate: every}
  2: {tap: {entity: light.kitchen}}
  3: {tap: {entity: light.desk}, knobs: {0: color_temp}, activate: only}
  4: {page: other}
  5: {tap: {entity: light.hall}, knobs: {0: brightness}, activate: turning_on}
  6: {tap: {entity: light.safe}, knobs: {0: brightness}, hold: true}
dials:
  0: {entity: media_player.room}
  1: {entity: media_player.room, label: Music}
pages:
  other:
    keys:
      1: {tap: {entity: light.kitchen}}
"""

LAMP = {
    "supported_color_modes": ["color_temp", "hs"],
    "color_mode": "hs",
    "brightness": 128,
    "hs_color": [210.0, 80.0],
    "color_temp_kelvin": None,
    "min_color_temp_kelvin": 2200,
    "max_color_temp_kelvin": 6500,
    "effect_list": ["Off", "Rainbow", "Pulse"],
    "effect": "Off",
}
FAN = {
    "supported_features": 9,
    "percentage": 50,
    "percentage_step": 25,
    "preset_modes": ["Auto", "Sleep"],
    "preset_mode": "Auto",
}


class Rooms(Deck):
    def __init__(self, tmp_path, ha, body=BODY, **timing) -> None:
        timing = {
            "knob_interval": 0.01,
            "choice_seconds": 0.15,
            "hold_seconds": 0.1,
            "panel_seconds": 0.3,
        } | timing
        super().__init__(tmp_path, ha, body, **timing)
        for entity_id, state, attributes in (
            ("light.desk", "off", dict(LAMP)),
            ("light.hall", "off", {"supported_color_modes": ["brightness"]}),
            ("light.safe", "off", {"supported_color_modes": ["brightness"]}),
            ("light.kitchen", "off", {}),
            ("fan.room", "on", dict(FAN)),
        ):
            ha.states[entity_id] = {
                "entity_id": entity_id,
                "state": state,
                "attributes": attributes,
            }
        self.ha = ha

    def on_now(self, entity_id: str = "light.desk") -> None:
        self.ha.states[entity_id]["state"] = "on"

    async def __aenter__(self):
        await self.bridge.start()
        await wait_until(lambda: 6 in self.bridge.views and self.bridge.views[1] == "on")
        return self

    def window(self) -> KnobsPanel | None:
        panel = self.bridge.panel
        return panel if isinstance(panel, KnobsPanel) else None

    async def active(self, title: str) -> KnobsPanel:
        await wait_until(lambda: self.window() is not None and self.window().title == title)
        return self.window()

    async def plain(self) -> None:
        await wait_until(lambda: self.window() is None)

    async def column(self, index: int, text: str, status: str = "") -> None:
        def there() -> bool:
            panel = self.window()
            if not panel:
                return False
            column = panel.columns[index]
            return (column.value, column.status) == (text, status)

        try:
            await wait_until(there)
        except TimeoutError:
            raise AssertionError(f"column {index}: {self.window()}") from None

    async def called(self, count: int) -> list:
        await wait_until(lambda: len(self.ha.calls) >= count)
        return self.ha.calls

    def framed(self, key: int) -> bool:
        image = Image.open(io.BytesIO(self.deck.images[key])).convert("RGB")
        return image.getpixel((6, 98)) == tokens.SELECTED

    async def quiet(self, seconds: float = 0.2) -> None:
        await asyncio.sleep(seconds)


# --- what a touch does ---


async def test_touching_a_lamp_that_is_off_switches_it_on_and_takes_the_knobs(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(0)
        panel = await d.active("desk")
        assert await d.called(1) == [("light", "toggle", {"entity_id": "light.desk"})]
        assert [c.name for c in panel.columns] == ["Brightness", "Colour", "Effect"]
        await wait_until(lambda: d.framed(0))
        assert not d.framed(2) and not d.framed(3)  # the same lamp on another key is not it


async def test_a_lamp_already_on_is_only_taken_then_switched_off(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.on_now()
        await fake_ha.push(fake_ha.states["light.desk"])
        await wait_until(lambda: d.bridge.views[0] == "on")
        d.deck.press_key(0)
        await d.active("desk")
        await d.quiet()
        assert fake_ha.calls == []
        d.deck.press_key(0)
        assert (await d.called(1))[0][1] == "toggle"
        await d.plain()
        await wait_until(lambda: not d.framed(0))


async def test_every_touch_can_act_and_keep_the_knobs(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(1)
        await d.active("room")
        await d.called(1)
        await wait_until(lambda: d.bridge.views[1] == "off")
        d.deck.press_key(1)
        assert len(await d.called(2)) == 2
        await d.active("room")


async def test_the_knobs_can_be_taken_only_when_the_touch_switches_on(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(5)
        await d.active("hall")
        await d.called(1)
        await wait_until(lambda: d.bridge.views[5] == "on")
        d.deck.press_key(5)
        await d.called(2)
        await d.plain()
        await wait_until(lambda: d.bridge.views[5] == "off")
        d.on_now("light.hall")
        await fake_ha.push(fake_ha.states["light.hall"])
        await wait_until(lambda: d.bridge.views[5] == "on")
        d.deck.press_key(5)  # switches it off: no knobs
        await d.called(3)
        await d.quiet()
        assert d.window() is None


async def test_a_touch_can_only_take_the_knobs(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)
        await d.active("desk")
        d.deck.press_key(3)
        await d.quiet()
        assert fake_ha.calls == []
        await d.active("desk")


async def test_a_held_key_is_only_taken_by_a_touch(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(6)
        d.deck.release_key(6)  # at once: a slow host takes longer than the hold to draw
        await d.active("safe")
        await d.quiet()
        assert fake_ha.calls == []
        d.deck.press_key(6)
        assert (await d.called(1))[0][:2] == ("light", "toggle")


async def test_knob_press_on_a_held_key_has_to_be_held_too(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(6)
        d.deck.release_key(6)
        await d.active("safe")
        d.deck.press_dial(0)
        d.deck.release_dial(0)
        await d.quiet()
        assert fake_ha.calls == []
        d.deck.press_dial(0)
        assert (await d.called(1))[0][:2] == ("light", "toggle")


# --- the knobs ---


async def test_an_assigned_knob_turns_the_parameter_and_the_others_do_as_usual(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(1)
        panel = await d.active("room")
        assert (panel.columns[1].name, panel.columns[1].value) == ("Music", "")
        d.deck.rotate_dial(0, 1)
        calls = await d.called(2)
        assert calls[1][:2] == ("fan", "set_percentage")
        d.deck.rotate_dial(1, 1)  # unchanged: the volume, on its own window
        await wait_until(lambda: any(c[1] == "volume_set" for c in fake_ha.calls))
        await wait_until(lambda: d.window() is None)
        await d.active("room")  # which then gives the window back


async def test_brightness_is_shown_while_turning_and_confirmed(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.on_now()
        await fake_ha.push(fake_ha.states["light.desk"])
        await wait_until(lambda: d.bridge.views[0] == "on")
        d.deck.press_key(0)
        await d.column(0, "50%")
        d.deck.rotate_dial(0, 1)
        d.deck.rotate_dial(0, 1)
        await d.column(0, "60%")
        assert fake_ha.calls[-1] == (
            "light",
            "turn_on",
            {"entity_id": "light.desk", "brightness_pct": 60},
        )
        assert d.window().columns[0].turning and not d.window().columns[1].turning


async def test_colour_goes_to_the_lamp(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.on_now()
        await fake_ha.push(fake_ha.states["light.desk"])
        await wait_until(lambda: d.bridge.views[0] == "on")
        d.deck.press_key(0)
        await d.column(1, "")
        d.deck.rotate_dial(1, -1)
        await wait_until(lambda: d.window().columns[1].hue == 200)
        await d.column(1, "")
        assert fake_ha.calls[-1][2]["hs_color"] == [200, 80]


async def test_an_effect_is_sent_once_the_knob_comes_to_rest(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha, choice_seconds=1.0) as d:
        d.on_now()
        await fake_ha.push(fake_ha.states["light.desk"])
        await wait_until(lambda: d.bridge.views[0] == "on")
        d.deck.press_key(0)
        await d.column(2, "Off")
        d.deck.rotate_dial(2, 1)
        await d.column(2, "Rainbow", "pending")
        await d.quiet(0.6)
        d.deck.rotate_dial(2, 1)
        await d.quiet(0.6)
        assert fake_ha.calls == []  # the wait starts again with each notch
        await d.column(2, "Pulse")
        assert fake_ha.calls == [
            ("light", "turn_on", {"entity_id": "light.desk", "effect": "Pulse"})
        ]


async def test_a_fan_preset(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(1)
        await d.active("room")
        await wait_until(lambda: d.bridge.views[1] == "off")
        d.deck.press_key(1)  # on again
        await d.column(2, "Auto")
        d.deck.rotate_dial(2, 1)
        await d.column(2, "Sleep")
        assert fake_ha.calls[-1][:2] == ("fan", "set_preset_mode")


async def test_what_cannot_be_read_is_said_and_not_sent(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)  # the lamp is off
        await d.column(0, "OFF", "unavailable")
        d.deck.rotate_dial(0, 1)
        await d.quiet()
        assert fake_ha.calls == []


async def test_a_coloured_lamp_turns_white_at_the_first_notch(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.on_now()
        await fake_ha.push(fake_ha.states["light.desk"])
        await wait_until(lambda: d.bridge.views[3] == "on")
        d.deck.press_key(3)
        await d.column(0, "Colour")
        d.deck.rotate_dial(0, -1)
        await d.column(0, "4000 K")
        # and back to the colour it had
        d.deck.press_key(0)
        await d.column(1, "White")
        d.deck.rotate_dial(1, 1)
        await wait_until(lambda: d.window().columns[1].hue == 210)


async def test_a_refused_parameter_shows_the_error(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(1)
        await d.active("room")
        await d.called(1)
        fake_ha.fail_services = True
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: d.window() and d.window().columns[0].status == "error")


async def test_pressing_an_assigned_knob_does_what_the_key_does(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)  # only takes the knobs
        await d.active("desk")
        d.deck.press_dial(0)
        assert (await d.called(1))[0] == ("light", "toggle", {"entity_id": "light.desk"})
        await d.active("desk")


# --- leaving ---


async def test_the_knobs_go_back_after_a_while_without_a_touch(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.bridge.config.knob_seconds = 1.0
        d.deck.press_key(3)
        await d.active("desk")
        await d.quiet(0.6)
        d.deck.rotate_dial(0, 1)  # starts the time again
        await d.quiet(0.6)
        assert d.window() is not None
        await d.plain()
        await wait_until(lambda: not d.framed(3))
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: any(c[1] == "volume_set" for c in fake_ha.calls))


async def test_pressing_the_window_gives_the_knobs_back(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)
        await d.active("desk")
        d.deck.press_key(13)
        await d.plain()


async def test_changing_page_gives_the_knobs_back(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)
        await d.active("desk")
        d.deck.press_key(4)
        await d.on("other", 1)
        await d.plain()
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: any(c[1] == "volume_set" for c in fake_ha.calls))


async def test_another_key_with_knobs_takes_them_over_and_other_keys_leave_them(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)
        await d.active("desk")
        d.deck.press_key(2)  # an ordinary key
        await d.called(1)
        await d.active("desk")
        d.deck.press_key(1)
        await d.active("room")
        await wait_until(lambda: d.framed(1) and not d.framed(3))


async def test_a_new_configuration_gives_the_knobs_back(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)
        await d.active("desk")
        d.bridge.apply_config(d.bridge.config)
        await d.plain()


async def test_an_entity_that_cannot_be_reached_is_not_taken(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        await fake_ha.change("light.desk", "unavailable")
        await wait_until(lambda: d.bridge.views[0] == "unavailable")
        d.deck.press_key(0)
        await d.quiet()
        assert d.window() is None and d.bridge.page == HOME


@pytest.mark.parametrize("written", ["", "window: {views: [clock]}\n"])
async def test_the_window_press_leaves_with_or_without_window_settings(tmp_path, fake_ha, written):
    async with Rooms(tmp_path, fake_ha, body=BODY + written) as d:
        d.deck.press_key(3)
        await d.active("desk")
        d.deck.press_key(13)
        await d.plain()


# --- holds and leftovers found in review ---

HELD_KNOB = BODY.replace(
    "dials:\n", "dials:\n  2: {press: {entity: light.kitchen}, hold: true}\n"
).replace(
    "keys:\n",
    "keys:\n  7: {tap: {entity: light.desk}, knobs: {2: brightness}, activate: only}\n",
    1,
)


def lamps(calls: list) -> list:
    return [call for call in calls if call[0] == "light"]


async def test_a_knob_held_for_one_key_stops_when_another_takes_the_knobs(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(6)
        d.deck.release_key(6)
        await d.active("safe")
        d.deck.press_dial(0)
        d.deck.press_key(1)
        d.deck.release_dial(0)
        await d.active("room")
        await d.quiet(0.3)
        assert lamps(fake_ha.calls) == []


async def test_letting_go_of_a_knob_leaves_a_hold_of_the_key_alone(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(6)  # and keeps it down
        d.deck.press_dial(0)
        d.deck.release_dial(0)
        assert (await d.called(1))[0][:2] == ("light", "toggle")


async def test_a_page_knob_held_stops_when_a_key_takes_it(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha, body=HELD_KNOB) as d:
        d.deck.press_dial(2)
        d.deck.press_key(7)
        await d.active("desk")
        await d.quiet(0.3)
        assert fake_ha.calls == []


async def test_only_taking_the_knobs_does_not_act_on_an_unknown_state(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        await fake_ha.change("light.desk", "unknown")
        await wait_until(lambda: d.bridge.ha.get_state("light.desk")["state"] == "unknown")
        d.deck.press_key(3)
        await d.active("desk")
        await d.quiet()
        assert fake_ha.calls == []


async def test_a_key_still_waiting_for_an_answer_can_be_taken_again(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        fake_ha.apply_services = False
        d.deck.press_key(3)
        await d.active("desk")
        d.deck.press_dial(0)
        await d.called(1)
        d.deck.press_key(13)
        await d.plain()
        d.deck.press_key(3)
        await d.active("desk")
        assert len(fake_ha.calls) == 1


async def test_stopping_leaves_no_key_framed(tmp_path, fake_ha):
    async with Rooms(tmp_path, fake_ha) as d:
        d.deck.press_key(3)
        await d.active("desk")
        await wait_until(lambda: d.framed(3))
    assert not d.framed(3)
