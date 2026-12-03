"""Turning and pressing knobs, from the fake deck to the fake Home Assistant."""

import asyncio

import pytest

from conftest import TOKEN, wait_until
from deckha.bridge.config import BridgeConfig, KeyBinding
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.renderer.render import KeyRenderer

LIGHT = "light.desk"


def dial(entity: str, **extra) -> KeyBinding:
    return KeyBinding(rotate={"entity": entity, **extra}, press={"entity": entity})


@pytest.fixture
def ha(fake_ha):
    fake_ha.states[LIGHT]["attributes"] = {"supported_color_modes": ["brightness"]}
    return fake_ha


class Rig:
    def __init__(self, ha, dials, keys=None, **timing):
        self.deck = FakeDeck()
        config = BridgeConfig(ha_url=ha.url, ha_token=TOKEN, dials=dials, keys=keys or {})
        timing = {
            "confirm_timeout": 0.3,
            "retry_initial": 0.02,
            "knob_interval": 0.05,
            "panel_seconds": 0.3,
        } | timing
        self.bridge = DeckBridge(config, deck=self.deck, **timing)

    async def __aenter__(self):
        await self.bridge.start()
        return self

    async def __aexit__(self, *exc):
        await self.bridge.stop()

    async def panel(self, **expected) -> None:
        def matches():
            panel = self.bridge.panel
            return panel is not None and all(getattr(panel, k) == v for k, v in expected.items())

        try:
            await wait_until(matches)
        except TimeoutError:
            raise AssertionError(f"panel is {self.bridge.panel}, expected {expected}") from None


async def test_the_window_is_a_clock_until_a_knob_moves_and_again_afterwards(ha):
    async with Rig(ha, {0: dial(LIGHT)}) as rig:
        assert rig.deck.window is None and rig.bridge.panel is None
        rig.deck.rotate_dial(0, 1)
        await rig.panel(value="5%", status="")
        assert rig.deck.window is not None
        await wait_until(lambda: rig.bridge.panel is None and rig.deck.window is None)


async def test_a_burst_of_turns_is_shown_at_once_and_sent_as_few_commands(ha):
    async with Rig(ha, {0: dial(LIGHT)}) as rig:
        for _ in range(8):
            rig.deck.rotate_dial(0, 1)
        await rig.panel(value="40%", status="pending")
        await rig.panel(value="40%", status="")
        assert ha.calls == [("light", "turn_on", {"entity_id": LIGHT, "brightness_pct": 40})]


async def test_turns_during_a_command_are_followed_by_the_latest_value(ha):
    ha.hold_services = asyncio.Event()
    async with Rig(ha, {0: dial(LIGHT)}, confirm_timeout=2) as rig:
        rig.deck.rotate_dial(0, 1)
        await wait_until(lambda: len(ha.calls) == 1)
        for _ in range(3):
            rig.deck.rotate_dial(0, 1)
        await rig.panel(value="20%", status="pending")
        ha.hold_services.set()
        await rig.panel(value="20%", status="")
        assert [call[2]["brightness_pct"] for call in ha.calls] == [5, 20]


async def test_failed_adjustment_is_reported_then_the_real_value_returns(ha):
    ha.fail_services = True
    async with Rig(ha, {0: dial(LIGHT)}, panel_seconds=1, error_seconds=0.1) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(status="error")
        await rig.panel(status="", value="OFF")


async def test_unconfirmed_adjustment_is_an_error(ha):
    ha.apply_services = False
    async with Rig(ha, {0: dial(LIGHT)}, confirm_timeout=0.1, panel_seconds=1) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(status="error")


async def test_offline_knob_says_so_and_sends_nothing(offline_ha):
    async with Rig(offline_ha, {0: dial(LIGHT)}) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(status="offline")
        assert offline_ha.calls == []


@pytest.mark.parametrize(
    ("entity", "status"),
    [("light.nowhere", "missing"), ("scene.movie", "unavailable")],
)
async def test_knob_on_something_not_adjustable(ha, entity, status):
    async with Rig(ha, {0: dial(entity)}) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(status=status)
        assert ha.calls == []


async def test_a_garage_cannot_be_opened_by_knob(ha):
    ha.states["cover.garage"]["attributes"]["current_position"] = 0
    async with Rig(ha, {0: dial("cover.garage")}) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(status="error")
        await asyncio.sleep(0.15)
        assert ha.calls == []


async def test_pressing_a_knob_toggles_and_shows_the_result(ha):
    async with Rig(ha, {0: dial(LIGHT)}) as rig:
        rig.deck.press_dial(0)
        await rig.panel(active=True, status="")
        assert ha.calls == [("light", "toggle", {"entity_id": LIGHT})]


async def test_the_last_knob_used_owns_the_window(ha):
    ha.states["media_player.room"] = {
        "entity_id": "media_player.room",
        "state": "playing",
        "attributes": {"volume_level": 0.4, "friendly_name": "Room"},
    }
    async with Rig(ha, {0: dial(LIGHT), 1: dial("media_player.room")}) as rig:
        rig.deck.rotate_dial(0, 1)
        rig.deck.rotate_dial(1, 1)
        await rig.panel(label="Room", value="45%", status="")
        assert {call[1] for call in ha.calls} == {"turn_on", "volume_set"}


async def test_stopping_returns_the_window_to_the_clock(ha):
    rig = Rig(ha, {0: dial(LIGHT)}, panel_seconds=5)
    async with rig:
        rig.deck.rotate_dial(0, 1)
        await wait_until(lambda: rig.deck.window is not None)
    assert rig.deck.window is None


# Media players: HA accepts a command quickly but may report its effect much later (Spotify).

PLAYER = "media_player.room"


@pytest.fixture
def slow_player(ha):
    ha.states[PLAYER] = {
        "entity_id": PLAYER,
        "state": "playing",
        "attributes": {"volume_level": 0.4, "friendly_name": "Room"},
    }
    ha.apply_services = False  # accepted, nothing reported back
    return ha


async def report_volume(ha, level: float) -> None:
    ha.states[PLAYER]["attributes"]["volume_level"] = level
    await ha.push(ha.states[PLAYER])


async def test_accepted_volume_is_not_an_error_and_is_kept_until_reported(slow_player):
    async with Rig(slow_player, {0: dial(PLAYER)}, confirm_timeout=0.1, panel_seconds=5) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(value="45%", status="pending")
        await rig.panel(value="45%", status="")
        await report_volume(slow_player, 0.38)  # a stale report
        await asyncio.sleep(0.2)
        await rig.panel(value="45%", status="")

        rig.deck.rotate_dial(0, 1)  # counts from what was asked, not from the stale report
        await rig.panel(value="50%", status="")
        assert [call[2]["volume_level"] for call in slow_player.calls] == [0.45, 0.5]


async def test_once_reported_the_player_is_followed_again(slow_player):
    async with Rig(slow_player, {0: dial(PLAYER)}, panel_seconds=5) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(value="45%", status="")
        await report_volume(slow_player, 0.45)
        await asyncio.sleep(0.05)
        await report_volume(slow_player, 0.7)  # changed from the phone
        await rig.panel(value="70%")


async def test_a_volume_never_reported_is_given_up(slow_player):
    async with Rig(slow_player, {0: dial(PLAYER)}, panel_seconds=5, assume_seconds=0.2) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(value="45%", status="")
        await rig.panel(value="40%", status="")


async def test_a_refused_volume_command_is_still_an_error(slow_player):
    slow_player.fail_services = True
    async with Rig(slow_player, {0: dial(PLAYER)}, panel_seconds=5, error_seconds=0.1) as rig:
        rig.deck.rotate_dial(0, 1)
        await rig.panel(status="error")
        await rig.panel(status="", value="40%")


async def test_accepted_play_pause_without_a_report_is_not_an_error(slow_player, caplog):
    async with Rig(slow_player, {0: dial(PLAYER)}, confirm_timeout=0.1, panel_seconds=5) as rig:
        rig.deck.press_dial(0)
        await rig.panel(status="pending")
        await rig.panel(status="")
        assert slow_player.calls == [("media_player", "media_play_pause", {"entity_id": PLAYER})]
        assert not [r for r in caplog.records if r.levelname == "ERROR"]


# Instrument keys (style: gauge) show the level of their entity.


def gauge(entity: str) -> KeyBinding:
    return KeyBinding(tap={"entity": entity}, label="Level", style="gauge")


def face(domain: str, value: str, fraction: float, active: bool, status: str = "") -> bytes:
    return KeyRenderer().render_gauge("Level", domain, value, fraction, active, status)


async def shows_image(rig, key: int, image: bytes) -> None:
    await wait_until(lambda: rig.deck.images.get(key) == image)


async def test_instrument_key_shows_the_level_and_follows_the_knob(ha):
    async with Rig(ha, {0: dial(LIGHT)}, keys={10: gauge(LIGHT)}) as rig:
        await shows_image(rig, 10, face("light", "OFF", 0, False))
        rig.deck.rotate_dial(0, 1)
        await shows_image(rig, 10, face("light", "5%", 0.05, True))


async def test_pressing_an_instrument_key_toggles(ha):
    async with Rig(ha, {}, keys={10: gauge(LIGHT)}) as rig:
        rig.deck.press_key(10)
        await shows_image(rig, 10, face("light", "100%", 1, True))
        assert ha.calls == [("light", "toggle", {"entity_id": LIGHT})]


async def test_instrument_key_keeps_the_volume_asked_of_a_slow_player(slow_player):
    keys = {11: gauge(PLAYER)}
    async with Rig(slow_player, {1: dial(PLAYER)}, keys=keys, panel_seconds=0.1) as rig:
        rig.deck.rotate_dial(1, 1)
        await wait_until(lambda: slow_player.calls and rig.bridge.panel is None)
        await shows_image(rig, 11, face("media_player", "45%", 0.45, True))


async def test_instrument_key_reports_a_knob_failure(ha):
    ha.fail_services = True
    async with Rig(ha, {0: dial(LIGHT)}, keys={10: gauge(LIGHT)}, error_seconds=1) as rig:
        rig.deck.rotate_dial(0, 1)
        await wait_until(lambda: rig.bridge.views.get(10) == "error")


@pytest.mark.parametrize("entity", ["scene.movie", "light.nowhere"])
async def test_instrument_key_without_a_level_looks_like_an_ordinary_key(ha, entity):
    async with Rig(ha, {}, keys={10: gauge(entity)}) as rig:
        view = "neutral" if entity.startswith("scene") else "missing"
        expected = KeyRenderer().render_key("Level", view, entity.split(".")[0])
        await shows_image(rig, 10, expected)


@pytest.mark.parametrize("gesture", ["rotate", "press"])
async def test_debug_log_times_the_feedback_of_a_gesture(ha, caplog, gesture):
    caplog.set_level("DEBUG", logger="deckha.bridge.core")
    async with Rig(ha, {0: dial(LIGHT)}) as rig:
        rig.deck.rotate_dial(0, 1) if gesture == "rotate" else rig.deck.press_dial(0)
        await wait_until(lambda: "Feedback on deck" in caplog.text)
