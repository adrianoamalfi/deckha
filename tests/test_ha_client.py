import asyncio
import logging

import pytest

from conftest import TOKEN, wait_until
from deckha.ha.client import HAAuthError, HAClient, HAUnavailableError


def make_client(url: str, token: str = TOKEN) -> HAClient:
    return HAClient(url, token, retry_initial=0.02, retry_max=0.05)


async def test_start_caches_states_and_receives_changes(fake_ha):
    client = make_client(fake_ha.url)
    received = asyncio.Queue()
    client.on_state_changed(lambda entity_id, state: received.put_nowait(state["state"]))
    await client.start()
    try:
        await wait_until(lambda: client.online)
        assert client.get_state("light.desk")["state"] == "off"
        await client.call_service("light", "toggle", "light.desk")
        assert await asyncio.wait_for(received.get(), 2) == "on"
    finally:
        await client.stop()


async def test_start_succeeds_while_home_assistant_is_absent_then_connects(offline_ha):
    client = make_client(offline_ha.url)
    changes = []
    client.on_connection(changes.append)
    await client.start()
    try:
        assert not client.online
        with pytest.raises(HAUnavailableError):
            await client.call_service("light", "toggle", "light.desk")

        await offline_ha.start()

        await wait_until(lambda: client.online)
        assert changes == [True]
        assert client.get_state("light.desk")
    finally:
        await client.stop()


async def test_reconnection_reads_changes_missed_while_away(fake_ha):
    client = make_client(fake_ha.url)
    changes = []
    client.on_connection(changes.append)
    await client.start()
    try:
        await wait_until(lambda: client.online)
        await fake_ha.change("light.desk", "on", notify=False)
        del fake_ha.states["scene.movie"]

        await fake_ha.drop_connections()

        await wait_until(lambda: changes == [True, False, True])
        assert client.get_state("light.desk")["state"] == "on"
        assert client.get_state("scene.movie") is None
    finally:
        await client.stop()


async def test_wrong_token_fails_on_start(fake_ha):
    client = make_client(fake_ha.url, "wrong")
    with pytest.raises(HAAuthError, match="token"):
        await client.start()
    await client.stop()


async def test_token_revoked_later_is_reported_once_and_not_retried(fake_ha):
    client = make_client(fake_ha.url)
    errors = []
    client.on_auth_failure(errors.append)
    await client.start()
    try:
        await wait_until(lambda: client.online)
        client.token = "revoked"
        client._session.headers["Authorization"] = "Bearer revoked"
        await fake_ha.drop_connections()
        await wait_until(lambda: errors)
        await asyncio.sleep(0.15)
        assert len(errors) == 1 and not client.online
    finally:
        await client.stop()


async def test_stop_ends_the_connection_task(fake_ha):
    client = make_client(fake_ha.url)
    await client.start()
    await wait_until(lambda: client.online)

    await client.stop()
    await asyncio.sleep(0.1)

    assert fake_ha.ws_connections == 1


async def test_token_never_reaches_the_logs(fake_ha, caplog):
    caplog.set_level(logging.DEBUG)
    client = make_client(fake_ha.url)
    await client.start()
    await wait_until(lambda: client.online)
    await client.call_service("light", "toggle", "light.desk")
    await fake_ha.drop_connections()
    await asyncio.sleep(0.1)
    await client.stop()

    assert TOKEN[:12] not in caplog.text and TOKEN[-12:] not in caplog.text
