"""The editor says whether Home Assistant automations can reach the deck."""

import pytest

from conftest import wait_until
from test_web import Site
from test_web_pages import view


@pytest.mark.parametrize("admin", [True, False])
async def test_the_editor_is_told_whether_automations_reach_the_deck(fake_ha, tmp_path, admin):
    fake_ha.admin = admin
    async with Site(fake_ha, tmp_path / "keys.yaml") as s:
        await s.sign_in()
        await wait_until(lambda: s.bridge.ha.commands is not None)
        shown = await view(s)
        assert shown["commands"] is admin


async def test_nothing_is_claimed_while_home_assistant_is_away(fake_ha, tmp_path):
    async with Site(fake_ha, tmp_path / "keys.yaml") as s:
        await s.sign_in()
        await wait_until(lambda: s.bridge.ha.commands is True)
        s.bridge.ha.online = False
        assert (await view(s))["commands"] is None
