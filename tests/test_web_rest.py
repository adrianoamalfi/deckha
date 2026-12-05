"""Screen rest, the way back to the first page and automatic pages, set from the browser."""

import pytest

from conftest import wait_until
from deckha.bridge.config import BridgeConfig
from deckha.bridge.rest import AutoPage, RestSettings
from test_web import Site
from test_web_controls import send
from test_web_pages import add, view

NIGHT = {
    "after": 5,
    "dim": 10,
    "offAfter": 15,
    "hours": "23:00-07:00",
    "entity": "binary_sensor.night",
    "state": "off",
}
NOTHING = {"standby": None, "homeAfter": None, "rules": [], "knobSeconds": 10}


@pytest.fixture
def site(fake_ha, tmp_path):
    for entity, state in (("binary_sensor.night", "on"), ("media_player.room", "idle")):
        fake_ha.states[entity] = {"entity_id": entity, "state": state, "attributes": {}}
    fake_ha.states["sun.sun"] = {"entity_id": "sun.sun", "state": "above_horizon", "attributes": {}}
    return Site(fake_ha, tmp_path / "keys.yaml")


async def save(s: Site, **changes) -> tuple[int, dict]:
    shown = await view(s)
    body = {"version": shown["version"]} | shown["behaviour"] | changes
    return await send(s, "PUT", "/api/behaviour", body)


async def test_the_behaviour_needs_a_session(site):
    async with site as s:
        before = s.path.read_text()
        status, _ = await send(s, "PUT", "/api/behaviour", {})
        assert status == 401
        assert s.path.read_text() == before


async def test_nothing_is_set_at_first(site):
    async with site as s:
        await s.sign_in()
        assert (await view(s))["behaviour"] == NOTHING


async def test_everything_is_saved_read_back_and_used(site, fake_ha):
    async with site as s:
        await s.sign_in()
        page = await add(s, "Media")
        rules = [{"entity": "media_player.room", "state": "playing", "page": page}]
        status, body = await save(s, standby=NIGHT, homeAfter=10, rules=rules)
        assert status == 200, body
        assert (await view(s))["behaviour"] == {
            "standby": NIGHT,
            "homeAfter": 10,
            "rules": rules,
            "knobSeconds": 10,
        }
        written = BridgeConfig.load(s.path)
        assert written.standby == RestSettings(
            300, 10, 900, (23 * 60, 7 * 60), "binary_sensor.night", "off"
        )
        assert written.home_after == 600
        assert written.auto_pages == [AutoPage("media_player.room", "playing", page)]
        assert s.bridge.config.standby == written.standby
        s.bridge.use_seconds = 0
        fake_ha.states["media_player.room"]["state"] = "playing"
        await fake_ha.push(fake_ha.states["media_player.room"])
        await wait_until(lambda: s.bridge.page == page)


async def test_the_state_words_on_and_off_stay_words(site):
    async with site as s:
        await s.sign_in()
        rules = [{"entity": "binary_sensor.night", "state": "on", "page": "home"}]
        status, body = await save(s, standby=NIGHT, rules=rules)
        assert status == 200, body
        text = s.path.read_text()
        assert 'state: "off"' in text and 'state: "on"' in text


async def test_clearing_everything_leaves_the_file_as_it_was(site):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        rules = [{"entity": "media_player.room", "state": "playing", "page": "home"}]
        await save(s, standby=NIGHT, homeAfter=10, rules=rules)
        status, body = await save(s, **NOTHING)
        assert status == 200, body
        assert s.path.read_text().split() == before.split()
        assert s.bridge.config.standby is None


async def test_what_was_written_by_hand_is_kept(site):
    async with site as s:
        await s.sign_in()
        by_hand = (
            "# the evenings\n"
            "standby:\n  after: 5  # minutes\n  dim: 30\n"
            "home_after: 2  # back soon\n"
            "auto_pages:\n  # music first\n"
            "  - {entity: media_player.room, state: playing, page: home}\n"
        )
        s.path.write_text(by_hand + s.path.read_text())
        shown = (await view(s))["behaviour"]
        assert shown["standby"] == {
            "after": 5, "dim": 30, "offAfter": None, "hours": "", "entity": "", "state": "on"
        }  # fmt: skip
        before = s.path.read_text()
        status, body = await save(s)
        assert status == 200, body
        assert s.path.read_text() == before  # nothing changed, nothing rewritten
        status, body = await save(s, standby=shown["standby"] | {"after": 1.5})
        assert status == 200, body
        text = s.path.read_text()
        assert "after: 1.5 # minutes" in text  # the comment keeps its column
        assert "# the evenings" in text and "# back soon" in text and "# music first" in text
        status, body = await save(s, homeAfter=3)
        assert status == 200, body
        assert "home_after: 3  # back soon" in s.path.read_text()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"standby": NIGHT | {"after": None, "hours": "", "entity": ""}}, "when the screen"),
        ({"standby": NIGHT | {"after": 0}}, "above 0"),
        ({"standby": NIGHT | {"offAfter": True}}, "above 0"),
        ({"standby": NIGHT | {"dim": 101}}, "from 0 to 100"),
        ({"standby": NIGHT | {"hours": "23:00-"}}, "both ends"),
        ({"standby": NIGHT | {"hours": "07:00-07:00"}}, "must differ"),
        ({"standby": NIGHT | {"entity": "night"}}, "entity"),
        ({"standby": NIGHT | {"state": " "}}, "state"),
        ({"standby": 5}, "standby"),
        ({"homeAfter": -1}, "above 0"),
        ({"rules": [{"entity": "", "state": "on", "page": "home"}]}, "Rule 1"),
        ({"rules": [{"entity": "sun.sun", "state": "", "page": "home"}]}, "Rule 1"),
        ({"rules": [{"entity": "sun.sun", "state": "on", "page": "gone"}]}, "Rule 1"),
        ({"rules": "all"}, "rules"),
    ],
)
async def test_impossible_settings_are_refused(site, changes, message):
    async with site as s:
        await s.sign_in()
        before = s.path.read_text()
        status, body = await save(s, **changes)
        assert status == 400 and message in body["error"], body
        assert s.path.read_text() == before


async def test_a_page_shown_by_a_rule_is_not_removed(site):
    async with site as s:
        await s.sign_in()
        page = await add(s, "Media")
        await save(s, rules=[{"entity": "media_player.room", "state": "playing", "page": page}])
        version = (await view(s))["version"]
        status, body = await send(s, "DELETE", f"/api/pages/{page}?version={version}")
        assert status == 400 and "automatic page" in body["error"].lower()


async def test_the_sun_can_be_chosen(site):
    async with site as s:
        await s.sign_in()
        async with s.http.get("/api/entities?read=1") as reply:
            found = {entity["id"] for entity in await reply.json()}
        assert {"sun.sun", "binary_sensor.night"} <= found
