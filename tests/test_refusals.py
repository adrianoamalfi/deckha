"""What Home Assistant refuses: the reason is kept, said on the deck, and not offered again."""

import asyncio

from conftest import TOKEN, wait_until
from deckha.bridge import actions
from deckha.bridge.core import Notice
from deckha.renderer.render import label_is_cut
from test_pages import Deck
from test_web import site  # noqa: F401 (fixture)

BODY = """
keys:
  0: {tap: {entity: light.desk}}
  3: {label: Music, tap: {entity: media_player.room}}
"""

PLAY, PAUSE, VOLUME_SET, PREVIOUS, NEXT = 16384, 1, 4, 16, 32
SPOTIFY = PLAY | PAUSE | VOLUME_SET | PREVIOUS | NEXT | 2048


def said(caplog) -> str:
    return "\n".join(record.getMessage() for record in caplog.records)


async def test_the_reason_home_assistant_gives_is_written_without_the_token(
    tmp_path, fake_ha, caplog
):
    fake_ha.refusal = (400, f"Entity does not\nsupport this action {TOKEN} " + "x" * 400)
    async with Deck(tmp_path, fake_ha, BODY) as d:
        with caplog.at_level("INFO", logger="deckha"):
            d.deck.press_key(0)
            await wait_until(lambda: "Failed light.toggle" in said(caplog))
        line = next(t for t in said(caplog).splitlines() if "Failed light.toggle" in t)
        assert "HTTP 400: Entity does not support this action ***" in line
        assert len(line) < 330
        assert TOKEN not in said(caplog)


async def test_playing_with_nothing_to_play_says_so_on_the_window(tmp_path, fake_ha):
    fake_ha.refusal = (400, "Entity does not support this action")
    async with Deck(tmp_path, fake_ha, BODY) as d:
        fake_ha.states["media_player.room"]["attributes"] = {"supported_features": 2048}
        await fake_ha.change("media_player.room", "idle")
        await wait_until(lambda: d.bridge.views.get(3) == "off")
        d.deck.press_key(3)
        await wait_until(lambda: isinstance(d.bridge.panel, Notice))
        assert d.bridge.panel == Notice("Music", "Nothing playing", True)
        await wait_until(lambda: not isinstance(d.bridge.panel, Notice))


async def test_other_refusals_leave_the_window_alone(tmp_path, fake_ha):
    fake_ha.refusal = (400, "No")
    async with Deck(tmp_path, fake_ha, BODY) as d:
        d.deck.press_key(3)  # playing
        await wait_until(lambda: d.bridge.views.get(3) == "error")
        assert not isinstance(d.bridge.panel, Notice)


def offered(features, state="playing") -> list[str]:
    entity = {"state": state, "attributes": {"supported_features": features}}
    return [service for service, _ in actions.offered("media_player", entity)]


def test_a_player_that_is_playing_is_offered_only_what_it_declares():
    assert offered(SPOTIFY) == [
        "", "media_next_track", "media_previous_track", "volume_up", "volume_down",
    ]  # fmt: skip


def test_a_player_at_rest_declares_too_little_to_judge():
    everything = [service for service, _ in actions.CHOICES["media_player"]]
    assert offered(2048, "idle") == everything
    assert offered(2048, "off") == everything


def test_without_a_declaration_or_for_other_kinds_everything_is_offered():
    assert actions.offered("media_player", {"state": "playing", "attributes": {}}) == list(
        actions.CHOICES["media_player"]
    )
    assert actions.offered("light", {"state": "on", "attributes": {}}) == list(
        actions.CHOICES["light"]
    )


async def test_the_editor_does_not_offer_what_the_player_cannot_do(fake_ha, site):  # noqa: F811
    fake_ha.states["media_player.room"] = {
        "entity_id": "media_player.room",
        "state": "playing",
        "attributes": {"supported_features": SPOTIFY},
    }
    async with site as s:
        await s.sign_in()
        await wait_until(lambda: s.bridge.ha.get_state("media_player.room"))
        async with s.http.get("/api/entities") as reply:
            found = {e["id"]: e for e in await reply.json()}
    services = [a["service"] for a in found["media_player.room"]["actions"]]
    assert "media_next_track" in services and "media_stop" not in services


async def test_the_preview_says_when_the_name_is_cut(site):  # noqa: F811
    long = "Advanced energy monitoring smartplug number four"
    async with site as s:
        await s.sign_in()
        for label, style, cut in (("Desk", "", None), (long, "", "cut"), (long, "gauge", "cut")):
            form = {"index": 0, "entity": "light.desk", "label": label, "style": style}
            async with s.http.post("/api/preview", json=form) as reply:
                assert reply.status == 200, await reply.text()
                assert reply.headers.get("X-Name") == cut, (label, style)
        form = {"index": 0, "entity": "light.desk", "label": long, "hide": ["label"]}
        async with s.http.post("/api/preview", json=form) as reply:
            assert reply.headers.get("X-Name") is None


async def test_a_press_on_the_refusal_only_closes_it(tmp_path, fake_ha):
    fake_ha.refusal = (400, "No")
    async with Deck(tmp_path, fake_ha, BODY, error_seconds=5) as d:
        await fake_ha.change("media_player.room", "idle")
        await wait_until(lambda: d.bridge.views.get(3) == "off")
        await fake_ha.command({"command": "notify", "title": "Door", "id": "door"})
        await wait_until(lambda: d.bridge.notices)
        d.deck.press_key(3)
        await wait_until(lambda: isinstance(d.bridge.panel, Notice))
        d.deck.press_key(13)
        await wait_until(lambda: not isinstance(d.bridge.panel, Notice))
        assert d.bridge.notices, "the notice nobody saw is still there"


async def test_the_refusal_names_the_key_that_was_pressed_even_after_leaving(tmp_path, fake_ha):
    fake_ha.refusal = (400, "No")
    body = (
        BODY + "pages:\n  other:\n    keys:\n      3: {label: Other, tap: {entity: light.desk}}\n"
    )
    async with Deck(tmp_path, fake_ha, body, error_seconds=5) as d:
        fake_ha.hold_services = asyncio.Event()
        await fake_ha.change("media_player.room", "idle")
        await wait_until(lambda: d.bridge.views.get(3) == "off")
        d.deck.press_key(3)
        await wait_until(lambda: fake_ha.calls)
        d.bridge._show("other")
        fake_ha.hold_services.set()
        await wait_until(lambda: isinstance(d.bridge.panel, Notice))
        assert d.bridge.panel.title == "Music"


async def test_a_gauge_key_is_judged_as_a_gauge(fake_ha, site):  # noqa: F811
    words = "Lampada grande della sala da pranzo vicino alla finestra".split()
    names = (" ".join(words[:n])[:m] for n in range(2, len(words)) for m in range(12, 50))
    name = next(t for t in names if label_is_cut(t, gauge=True) and not label_is_cut(t))
    fake_ha.states["light.desk"]["attributes"] = {
        "brightness": 128,
        "supported_color_modes": ["brightness"],
    }
    async with site as s:
        await s.sign_in()
        await fake_ha.change("light.desk", "on")
        await wait_until(lambda: s.bridge.views.get(0) == "on")
        form = {"index": 0, "entity": "light.desk", "label": name, "style": "gauge"}
        async with s.http.post("/api/preview", json=form) as reply:
            assert reply.headers.get("X-Name") == "cut", name
