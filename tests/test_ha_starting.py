"""While Home Assistant is still starting, a missing entity may simply not be there yet."""

import asyncio

from conftest import wait_until
from deckha.bridge.config import KeyBinding
from test_bridge import Rig, toggle

LATE = "light.late"
ODD_REPLY = "a list instead of an object"


def rig(ha, **timing) -> Rig:
    return Rig(ha, {0: toggle("light.desk"), 1: toggle(LATE)}, startup_poll=0.03, **timing)


def arrive(ha) -> None:
    ha.states[LATE] = {"entity_id": LATE, "state": "on", "attributes": {}}


async def test_a_missing_entity_is_awaited_while_starting(fake_ha, caplog):
    fake_ha.run_state = "STARTING"
    async with rig(fake_ha) as r:
        await r.shows(0, "off")
        await r.shows(1, "starting")
        r.deck.press_key(1)
        await asyncio.sleep(0.05)
        assert r.bridge.views[1] == "starting"
        assert fake_ha.calls == []
        assert "still starting" in caplog.text


async def test_available_keys_work_while_starting(fake_ha):
    fake_ha.run_state = "STARTING"
    async with rig(fake_ha) as r:
        r.deck.press_key(0)
        await r.shows(0, "on")


async def test_states_are_read_again_once_started(fake_ha):
    fake_ha.run_state = "STARTING"
    async with rig(fake_ha) as r:
        await r.shows(1, "starting")
        arrive(fake_ha)  # no event: only a new read can find it
        fake_ha.run_state = "RUNNING"
        await r.shows(1, "on")


async def test_an_entity_still_absent_after_start_is_not_found(fake_ha):
    fake_ha.run_state = "NOT_RUNNING"
    async with rig(fake_ha) as r:
        await r.shows(1, "starting")
        fake_ha.run_state = "RUNNING"
        await r.shows(1, "missing")


async def test_a_restart_goes_through_starting_again(fake_ha):
    async with rig(fake_ha) as r:
        await r.shows(1, "missing")
        fake_ha.run_state = "STARTING"
        await fake_ha.drop_connections()
        await r.shows(1, "starting")
        fake_ha.run_state = "RUNNING"
        await r.shows(1, "missing")


async def test_without_the_configuration_endpoint_home_assistant_counts_as_running(fake_ha):
    fake_ha.run_state = None  # answers 404
    async with rig(fake_ha) as r:
        await r.shows(1, "missing")


async def test_a_knob_on_a_missing_entity_says_starting(fake_ha):
    fake_ha.run_state = "STARTING"
    r = rig(fake_ha)
    r.bridge.config.dials[0] = KeyBinding(rotate={"entity": LATE})
    async with r:
        r.deck.rotate_dial(0, 1)
        await wait_until(lambda: r.bridge.panel and r.bridge.panel.status == "starting")


async def test_an_odd_reply_while_waiting_does_not_end_the_wait(fake_ha):
    fake_ha.run_state = "STARTING"
    async with rig(fake_ha) as r:
        await r.shows(1, "starting")
        fake_ha.run_state = ODD_REPLY
        await asyncio.sleep(0.1)
        fake_ha.run_state = "RUNNING"
        await r.shows(1, "missing")
