import asyncio
import io

import pytest
from PIL import Image

from conftest import TOKEN, wait_until
from deckha.bridge.config import BridgeConfig, KeyBinding
from deckha.bridge.core import DeckBridge
from deckha.ha.client import HAAuthError
from deckha.hid.fake import FakeDeck
from deckha.renderer.render import KeyRenderer


def toggle(entity: str, **extra) -> KeyBinding:
    return KeyBinding(tap={"entity": entity, **extra}, label=entity.split(".")[1])


class Rig:
    def __init__(self, ha, keys: dict[int, KeyBinding], **timing) -> None:
        self.ha = ha
        self.deck = FakeDeck()
        config = BridgeConfig(ha_url=ha.url, ha_token=TOKEN, brightness=60, keys=keys)
        timing = {"confirm_timeout": 0.3, "error_seconds": 0.2, "retry_initial": 0.02} | timing
        self.bridge = DeckBridge(config, deck=self.deck, **timing)

    async def __aenter__(self):
        await self.bridge.start()
        return self

    async def __aexit__(self, *exc):
        await self.bridge.stop()

    async def shows(self, key: int, view: str) -> None:
        try:
            await wait_until(lambda: self.bridge.views.get(key) == view)
        except TimeoutError:
            raise AssertionError(
                f"key {key} shows {self.bridge.views.get(key)!r}, not {view!r}"
            ) from None


async def test_start_sets_brightness_and_draws_configured_keys(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.desk")}) as rig:
        await rig.shows(0, "off")
        assert rig.deck.brightness == 60
        assert list(rig.deck.images) == [0]
        assert Image.open(io.BytesIO(rig.deck.images[0])).size == (196, 196)


async def test_key_press_shows_pending_then_the_confirmed_state(fake_ha):
    fake_ha.hold_services = asyncio.Event()
    async with Rig(fake_ha, {0: toggle("light.desk")}, confirm_timeout=2) as rig:
        await rig.shows(0, "off")
        before = rig.deck.images[0]

        rig.deck.press_key(0)
        await rig.shows(0, "pending")
        rig.deck.press_key(0)  # ignored while the first one is in flight
        fake_ha.hold_services.set()

        await rig.shows(0, "on")
        await wait_until(lambda: rig.deck.images[0] != before)
        assert fake_ha.calls == [("light", "toggle", {"entity_id": "light.desk"})]
    assert not rig.deck.connected


async def test_change_made_elsewhere_appears_on_the_key(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.desk")}) as rig:
        await rig.shows(0, "off")
        await fake_ha.change("light.desk", "on")
        await rig.shows(0, "on")
        await fake_ha.change("light.desk", "unavailable")
        await rig.shows(0, "unavailable")


async def test_failed_command_shows_error_then_the_real_state(fake_ha):
    fake_ha.fail_services = True
    async with Rig(fake_ha, {0: toggle("light.desk")}) as rig:
        await rig.shows(0, "off")
        rig.deck.press_key(0)
        await rig.shows(0, "error")
        await rig.shows(0, "off")


async def test_command_without_confirmation_ends_in_error(fake_ha):
    fake_ha.apply_services = False
    async with Rig(fake_ha, {0: toggle("light.desk")}, confirm_timeout=0.05) as rig:
        await rig.shows(0, "off")
        rig.deck.press_key(0)
        await rig.shows(0, "error")


async def test_scene_uses_turn_on_and_needs_no_state_change(fake_ha):
    async with Rig(fake_ha, {0: toggle("scene.movie")}) as rig:
        await rig.shows(0, "neutral")
        rig.deck.press_key(0)
        await wait_until(lambda: fake_ha.calls)
        await rig.shows(0, "neutral")
        assert fake_ha.calls == [("scene", "turn_on", {"entity_id": "scene.movie"})]


async def test_missing_entity_is_flagged_without_calling_anything(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.nowhere"), 1: toggle("light.desk")}) as rig:
        await rig.shows(0, "missing")
        await rig.shows(1, "off")
        rig.deck.press_key(0)
        await rig.shows(0, "error")
        assert fake_ha.calls == []


@pytest.mark.parametrize(
    "binding",
    [
        toggle("lock.door", service="unlock"),
        toggle("lock.door", service="open"),
        toggle("cover.garage"),
        toggle("cover.garage", service="open_cover"),
    ],
)
async def test_risky_actions_are_refused(fake_ha, binding):
    async with Rig(fake_ha, {0: binding}) as rig:
        await wait_until(lambda: rig.bridge.views.get(0) not in (None, "offline"))
        rig.deck.press_key(0)
        await rig.shows(0, "error")
        assert fake_ha.calls == []


async def test_deck_works_before_home_assistant_and_survives_its_restart(offline_ha):
    async with Rig(offline_ha, {0: toggle("light.desk")}) as rig:
        await rig.shows(0, "offline")
        rig.deck.press_key(0)
        await offline_ha.start()
        await rig.shows(0, "off")
        assert offline_ha.calls == []

        await offline_ha.change("light.desk", "on", notify=False)
        await offline_ha.stop()
        await rig.shows(0, "offline")
        await offline_ha.start()
        await rig.shows(0, "on")


async def test_stopping_leaves_no_stale_state_on_the_deck(fake_ha):
    rig = Rig(fake_ha, {0: toggle("light.desk")})
    async with rig:
        await rig.shows(0, "off")
        before = rig.deck.images[0]
    assert rig.bridge.views[0] == "offline"
    assert rig.deck.images[0] != before


async def test_hardware_button_calls_its_service(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.desk")}) as rig:
        rig.bridge.config.buttons[1] = toggle("light.desk")
        await rig.shows(0, "off")
        rig.deck.press_button(1)
        await rig.shows(0, "on")


async def test_unbound_key_does_nothing(fake_ha):
    async with Rig(fake_ha, {0: toggle("light.desk")}) as rig:
        await rig.shows(0, "off")
        rig.deck.press_key(7)
        rig.deck.press_key(0)
        await rig.shows(0, "on")
        assert len(fake_ha.calls) == 1


async def test_rejected_token_stops_the_start_and_releases_the_deck(fake_ha):
    rig = Rig(fake_ha, {0: toggle("light.desk")})
    rig.bridge.ha.token = "wrong"
    with pytest.raises(HAAuthError):
        await rig.bridge.start()
    await rig.bridge.stop()
    assert not rig.deck.connected
    assert rig.bridge.views[0] == "offline"


async def test_key_takes_name_and_icon_from_home_assistant(fake_ha):
    fake_ha.states["light.desk"]["attributes"] = {
        "friendly_name": "Desk lamp",
        "icon": "mdi:desk-lamp",
    }
    async with Rig(fake_ha, {0: KeyBinding(tap={"entity": "light.desk"})}) as rig:
        await rig.shows(0, "off")
        expected = KeyRenderer().render_key(
            label="Desk lamp", view="off", domain="light", icon="mdi:desk-lamp"
        )
        assert rig.deck.images[0] == expected

        fake_ha.states["light.desk"]["attributes"]["friendly_name"] = "Reading"
        await fake_ha.push(fake_ha.states["light.desk"])

        await wait_until(lambda: rig.deck.images[0] != expected)
