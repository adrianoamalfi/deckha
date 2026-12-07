"""Controls with `hold: true` act only when held down."""

import asyncio
import io

import pytest
from PIL import Image

from conftest import wait_until
from deckha.bridge import actions
from deckha.bridge.config import BridgeConfig, KeyBinding
from deckha.bridge.core import DeckBridge
from deckha.renderer import tokens
from deckha.renderer.render import KeyRenderer
from test_bridge import Rig, toggle

LIGHT = "light.desk"


def held(entity: str, **extra) -> KeyBinding:
    binding = toggle(entity, **extra)
    binding.hold = True
    return binding


def rig(ha, keys=None, **timing) -> Rig:
    timing = {"hold_seconds": 0.2, "hint_seconds": 0.1} | timing
    return Rig(ha, {0: held(LIGHT)} if keys is None else keys, **timing)


async def test_a_short_tap_runs_nothing_and_says_to_hold(fake_ha, caplog):
    caplog.set_level("INFO", logger="deckha.bridge.core")
    async with rig(fake_ha) as r:
        await r.shows(0, "off")
        r.deck.press_key(0)
        r.deck.release_key(0)
        await r.shows(0, "hold")
        await r.shows(0, "off")
        await asyncio.sleep(0.25)
        assert fake_ha.calls == []
        assert "Released light.toggle on light.desk after" in caplog.text


async def test_holding_runs_the_action_once(fake_ha, caplog):
    caplog.set_level("INFO", logger="deckha.bridge.core")
    async with rig(fake_ha) as r:
        r.deck.press_key(0)
        await r.shows(0, "hold")
        assert fake_ha.calls == []
        await r.shows(0, "on")
        r.deck.release_key(0)
        await asyncio.sleep(0.15)
        assert fake_ha.calls == [("light", "toggle", {"entity_id": LIGHT})]
        assert r.bridge.views[0] == "on"
        assert "Held light.toggle on light.desk for" in caplog.text


async def test_the_key_shows_the_progress_of_the_hold(fake_ha):
    async with rig(fake_ha, hold_seconds=0.6) as r:
        await r.shows(0, "off")
        frames = []
        draw = r.deck.set_key_image
        r.deck.set_key_image = lambda key, png: (frames.append(png), draw(key, png))
        r.deck.press_key(0)
        await r.shows(0, "on")
        renderer = KeyRenderer()
        expected = [renderer.render_hold("desk", step / 4) for step in range(4)]
        assert frames[:4] == expected


async def test_a_second_hold_after_a_short_tap_works(fake_ha):
    async with rig(fake_ha, hint_seconds=1) as r:
        r.deck.press_key(0)
        r.deck.release_key(0)
        r.deck.press_key(0)
        await r.shows(0, "on")
        assert len(fake_ha.calls) == 1


@pytest.mark.parametrize(
    ("entity", "service", "reached"),
    [("lock.door", "unlock", "unlocked"), ("cover.garage", "open_cover", "opening")],
)
async def test_a_risky_action_runs_when_held(fake_ha, entity, service, reached):
    async with rig(fake_ha, {0: held(entity, service=service)}, confirm_timeout=2) as r:
        r.deck.press_key(0)
        await wait_until(lambda: len(fake_ha.calls) == 1)
        await fake_ha.change(entity, reached)
        await r.shows(0, "neutral" if reached == "opening" else "on")


async def test_a_risky_action_is_not_run_by_a_short_tap(fake_ha):
    async with rig(fake_ha, {0: held("lock.door", service="unlock")}) as r:
        r.deck.press_key(0)
        r.deck.release_key(0)
        await asyncio.sleep(0.35)
        assert fake_ha.calls == []


async def test_a_missing_entity_answers_at_once_with_an_error(fake_ha):
    async with rig(fake_ha, {0: held("light.nowhere")}, error_seconds=1) as r:
        await r.shows(0, "missing")
        r.deck.press_key(0)
        await r.shows(0, "error")


async def test_offline_press_starts_no_hold(offline_ha, caplog):
    async with rig(offline_ha) as r:
        r.deck.press_key(0)
        await asyncio.sleep(0.3)
        assert r.bridge.views[0] == "offline"
        assert offline_ha.calls == []
        assert "offline" in caplog.text


async def test_losing_home_assistant_during_a_hold_runs_nothing(fake_ha):
    async with rig(fake_ha, hold_seconds=0.3, retry_initial=5) as r:
        r.deck.press_key(0)
        await r.shows(0, "hold")
        await fake_ha.drop_connections()
        await r.shows(0, "offline")
        await asyncio.sleep(0.4)
        assert fake_ha.calls == []


async def test_stopping_during_a_hold_runs_nothing(fake_ha):
    async with rig(fake_ha) as r:
        r.deck.press_key(0)
        await r.shows(0, "hold")
    await asyncio.sleep(0.3)
    assert fake_ha.calls == []


async def test_a_held_button_runs_the_action(fake_ha):
    r = rig(fake_ha, {})
    r.bridge.config.buttons[0] = held(LIGHT)
    async with r:
        r.deck.press_button(0)
        r.deck.release_button(0)
        await asyncio.sleep(0.3)
        assert fake_ha.calls == []
        r.deck.press_button(0)
        await wait_until(lambda: len(fake_ha.calls) == 1)


def knob_rig(ha) -> Rig:
    r = rig(ha, {})
    r.bridge.config.dials[0] = KeyBinding(
        rotate={"entity": LIGHT}, press={"entity": LIGHT}, hold=True
    )
    return r


async def test_a_held_knob_shows_the_hold_and_runs_once(fake_ha):
    async with knob_rig(fake_ha) as r:
        r.deck.press_dial(0)
        await wait_until(lambda: r.bridge.panel and r.bridge.panel.value == "HOLD")
        assert fake_ha.calls == []
        await wait_until(lambda: len(fake_ha.calls) == 1)
        r.deck.release_dial(0)
        assert fake_ha.calls == [("light", "toggle", {"entity_id": LIGHT})]


async def test_a_short_knob_press_runs_nothing(fake_ha):
    async with knob_rig(fake_ha) as r:
        r.deck.press_dial(0)
        r.deck.release_dial(0)
        await asyncio.sleep(0.35)
        assert fake_ha.calls == []


async def test_turning_a_held_knob_cancels_the_press(fake_ha):
    fake_ha.states[LIGHT]["attributes"] = {"supported_color_modes": ["brightness"]}
    async with knob_rig(fake_ha) as r:
        r.deck.press_dial(0)
        r.deck.rotate_dial(0, 1)
        await asyncio.sleep(0.35)
        assert [call[1] for call in fake_ha.calls] == ["turn_on"]


@pytest.mark.parametrize(
    ("domain", "service", "state", "expected"),
    [
        ("lock", "unlock", "unlocked", True),
        ("lock", "unlock", "unlocking", True),
        ("lock", "unlock", "locked", False),
        ("lock", "unlock", "jammed", False),
        ("lock", "open", "open", True),
        ("lock", "open", "locked", False),
        ("valve", "open_valve", "opening", True),
        ("valve", "open_valve", "closed", False),
    ],
)
def test_an_opening_is_confirmed_only_by_the_matching_state(domain, service, state, expected):
    assert actions.is_confirmed(domain, service, state, changed=True) is expected


@pytest.mark.parametrize(
    ("domain", "service"), [("cover", "set_cover_position"), ("valve", "set_valve_position")]
)
def test_a_new_position_needs_a_report_unless_already_there(domain, service):
    data, attributes = {"position": 50}, {"current_position": 20}
    confirmed = actions.is_confirmed
    assert confirmed(domain, service, "open", False, attributes, data) is False
    assert confirmed(domain, service, "open", True, attributes, data) is True
    assert confirmed(domain, service, "open", False, {"current_position": 50}, data) is True


def test_open_on_an_unlocked_lock_needs_a_change():
    assert actions.is_confirmed("lock", "open", "unlocked", changed=False) is False
    assert actions.is_confirmed("lock", "open", "unlocked", changed=True) is True


async def test_a_key_setting_the_position_a_cover_already_has_succeeds(fake_ha):
    fake_ha.states["cover.blind"] = {
        "entity_id": "cover.blind",
        "state": "open",
        "attributes": {"current_position": 50},
    }
    binding = toggle("cover.blind", service="set_cover_position", position=50)
    async with rig(fake_ha, {0: binding}, error_seconds=2) as r:
        r.deck.press_key(0)
        await wait_until(lambda: len(fake_ha.calls) == 1)
        await asyncio.sleep(0.45)
        assert r.bridge.views[0] == "on"


async def test_an_error_during_a_hold_cancels_it(fake_ha):
    fake_ha.states[LIGHT]["attributes"] = {"supported_color_modes": ["brightness"]}
    fake_ha.apply_services = False  # the turn is never confirmed
    r = knob_rig(fake_ha)
    r.bridge._hold_seconds = 0.6
    async with r:
        r.deck.rotate_dial(0, 1)
        await wait_until(lambda: len(fake_ha.calls) == 1)
        r.deck.press_dial(0)
        await wait_until(lambda: r.bridge.panel and r.bridge.panel.status == "error")
        await asyncio.sleep(0.6)
        assert [call[1] for call in fake_ha.calls] == ["turn_on"]


def load(tmp_path, body: str) -> BridgeConfig:
    path = tmp_path / "keys.yaml"
    path.write_text(body)
    return BridgeConfig.load(path)


def test_hold_is_read_on_keys_dials_and_buttons(tmp_path):
    config = load(
        tmp_path,
        """
keys:
  0_0: {tap: {entity: light.desk}, hold: true}
  0_1: {tap: {entity: light.desk}}
dials:
  0: {entity: light.desk, hold: true}
buttons:
  0: {tap: {entity: light.desk}, hold: true}
""",
    )
    assert config.keys[0].hold and not config.keys[1].hold
    assert config.dials[0].hold and config.buttons[0].hold
    assert config.dials[0].press == {"entity": "light.desk"}


@pytest.mark.parametrize(
    ("binding", "message"),
    [
        ("{tap: {entity: light.desk}, hold: 2}", r"keys\.0_0\.hold: expected true or false"),
        ("{tap: {entity: light.desk, hold: true}}", r"keys\.0_0\.tap\.hold.*next to tap"),
        ("{label: Desk, hold: true}", r"keys\.0_0\.hold: there is no press"),
    ],
)
def test_a_misplaced_hold_is_refused(tmp_path, binding, message):
    with pytest.raises(ValueError, match=message):
        load(tmp_path, f"keys:\n  0_0: {binding}\n")


def pixel(png: bytes, x: int, y: int):
    return Image.open(io.BytesIO(png)).convert("RGB").getpixel((x, y))


def test_the_frame_closes_clockwise():
    renderer = KeyRenderer()
    top_right, top_left = (150, 8), (46, 8)
    quarter = renderer.render_hold("Heating", 0.25)
    assert pixel(quarter, *top_right) == tokens.PENDING
    assert pixel(quarter, *top_left) == tokens.TRACK
    assert pixel(renderer.render_hold("Heating", 1), *top_left) == tokens.PENDING
    assert pixel(renderer.render_hold("Heating", 0), *top_right) == tokens.TRACK


def test_hold_seconds_default_is_one_second():
    assert DeckBridge(BridgeConfig(ha_url="http://ha.test"), deck=object())._hold_seconds == 1.0
