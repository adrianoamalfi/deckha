"""Running without a usable Home Assistant connection, so the editor can provide one."""

import asyncio

import pytest

from conftest import TOKEN, wait_until
from deckha import cli
from deckha.bridge.config import TOKEN_PLACEHOLDER, BridgeConfig, KeyBinding
from deckha.bridge.core import DeckBridge, Notice
from deckha.ha.client import HAAuthError
from deckha.hid.fake import FakeDeck

ADDRESS = "http://192.0.2.7:8080"


def bridge_for(url: str, token: str, address=lambda: ADDRESS, **timing) -> DeckBridge:
    keys = {0: KeyBinding(tap={"entity": "light.desk"})}
    config = BridgeConfig(ha_url=url, ha_token=token, keys=keys)
    timing = {"retry_initial": 0.02, "error_seconds": 0.2} | timing
    bridge = DeckBridge(config, deck=FakeDeck(), **timing)
    bridge.editor_address = address
    return bridge


async def test_without_a_token_the_deck_says_where_to_set_it(fake_ha):
    bridge = bridge_for(fake_ha.url, TOKEN_PLACEHOLDER)
    await bridge.start()
    try:
        assert bridge.problem == "setup"
        await wait_until(lambda: isinstance(bridge.panel, Notice))
        assert bridge.panel.detail == ADDRESS
        assert bridge.views[0] == "offline"
        assert fake_ha.ws_connections == 0
        assert bridge.deck.window is not None
    finally:
        await bridge.stop()
    assert bridge.deck.window is None  # nothing stale is left behind


async def test_the_address_appears_once_the_network_does(fake_ha):
    found = [None]
    bridge = bridge_for("", "", address=lambda: found[0], notice_seconds=0.02)
    await bridge.start()
    try:
        await wait_until(lambda: isinstance(bridge.panel, Notice))
        assert "network" in bridge.panel.detail
        found[0] = ADDRESS
        await wait_until(lambda: bridge.panel.detail == ADDRESS)
    finally:
        await bridge.stop()


async def test_connecting_needs_no_restart(fake_ha):
    bridge = bridge_for("", "")
    await bridge.start()
    try:
        await bridge.connect(fake_ha.url, TOKEN)
        assert bridge.problem is None
        await wait_until(lambda: bridge.views.get(0) == "off")
        await wait_until(lambda: bridge.panel is None)
        bridge.deck.press_key(0)
        await wait_until(lambda: bridge.views.get(0) == "on")
        await fake_ha.change("light.desk", "off")
        await wait_until(lambda: bridge.views.get(0) == "off")
    finally:
        await bridge.stop()


async def test_a_rejected_token_leaves_it_running_and_is_not_tried_again(fake_ha, caplog):
    bridge = bridge_for(fake_ha.url, "wrong-token-123")
    fatal = []
    bridge.on_fatal = fatal.append
    await bridge.start()
    try:
        assert bridge.problem == "token"
        await wait_until(lambda: isinstance(bridge.panel, Notice))
        assert "rejected" in bridge.panel.title.lower()
        attempts = fake_ha.ws_connections
        await fake_ha.drop_connections()
        with pytest.raises(TimeoutError):
            await wait_until(lambda: fake_ha.ws_connections > attempts, 0.3)
        assert not fatal
        assert "wrong-token-123" not in caplog.text

        await bridge.connect(fake_ha.url, TOKEN)
        await wait_until(lambda: bridge.views.get(0) == "off")
        assert bridge.problem is None
    finally:
        await bridge.stop()


async def test_a_token_revoked_while_running_does_not_stop_the_deck(fake_ha):
    bridge = bridge_for(fake_ha.url, TOKEN)
    fatal = []
    bridge.on_fatal = fatal.append
    await bridge.start()
    try:
        bridge.ha.token = "revoked"
        await fake_ha.drop_connections()
        await wait_until(lambda: bridge.problem == "token")
        await wait_until(lambda: bridge.views.get(0) == "offline")
        assert not fatal
    finally:
        await bridge.stop()


async def test_without_the_editor_a_rejected_token_still_stops_it(fake_ha):
    bridge = bridge_for(fake_ha.url, "wrong-token-123", address=None)
    with pytest.raises(HAAuthError):
        await bridge.start()
    await bridge.stop()


class StubEditor:
    host, port = "192.0.2.7", 8080

    def __init__(self, starts: bool) -> None:
        self.starts = starts

    async def start(self) -> bool:
        return self.starts

    async def stop(self) -> None:
        pass


@pytest.mark.parametrize(
    "token, error", [("wrong-token-123", HAAuthError), (TOKEN_PLACEHOLDER, ValueError)]
)
async def test_nothing_is_waited_for_if_the_editor_cannot_start(fake_ha, token, error):
    bridge = bridge_for(fake_ha.url, token, address=None)
    with pytest.raises(error):
        await asyncio.wait_for(cli._run(bridge, StubEditor(starts=False)), 2)
    assert not bridge.deck.connected


async def test_with_the_editor_the_deck_waits_for_a_token(fake_ha):
    bridge = bridge_for(fake_ha.url, TOKEN_PLACEHOLDER, address=None)
    running = asyncio.create_task(cli._run(bridge, StubEditor(starts=True)))
    try:
        await wait_until(lambda: isinstance(bridge.panel, Notice))
        assert bridge.panel.detail == "http://192.0.2.7:8080"
        assert not running.done()
    finally:
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)


async def test_an_address_that_is_not_text_is_left_to_the_editor():
    bridge = bridge_for(8123, TOKEN)
    await bridge.start()
    try:
        assert bridge.problem == "setup"
    finally:
        await bridge.stop()
