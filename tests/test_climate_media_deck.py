"""The knobs on a thermostat or a player: on the deck, with a made-up Home Assistant."""

from conftest import wait_until
from deckha import report
from deckha.bridge.core import KnobColumn, Notice
from deckha.hid.layout import WIDE_KEY
from deckha.renderer.render import KeyRenderer
from test_params_climate_media import HEATER, MUSIC, TV
from test_params_deck import Rooms
from test_web import Site
from test_web_controls import send
from test_web_pages import put, view

BODY = """
keys:
  0: {tap: {entity: climate.room}, knobs: {0: temperature, 1: mode, 2: preset}}
  1: {tap: {entity: climate.room}, knobs: {0: temperature, 1: mode}, hold: true}
  2: {tap: {entity: media_player.music}, knobs: {0: volume, 1: track, 2: source}}
  3: {tap: {entity: media_player.music, service: media_next_track}, knobs: {0: volume}}
  4: {tap: {entity: media_player.tv}, knobs: {0: volume, 1: track}, activate: only}
  5: {tap: {entity: media_player.music}, style: gauge}
  6: {tap: {entity: light.desk}}
  7: {tap: {entity: climate.room}, knobs: {0: temperature, 1: mode}, activate: only}
"""


class House(Rooms):
    def __init__(self, tmp_path, ha, mode="off", playing="playing", **timing) -> None:
        super().__init__(tmp_path, ha, BODY, **timing)
        for entity_id, state, attributes in (
            ("climate.room", mode, HEATER),
            ("media_player.music", playing, MUSIC),
            ("media_player.tv", "on", TV),
        ):
            ha.states[entity_id] = {
                "entity_id": entity_id,
                "state": state,
                "attributes": dict(attributes),
            }

    async def __aenter__(self):
        await self.bridge.start()
        await wait_until(lambda: 6 in self.bridge.views and self.bridge.views[6] == "off")
        return self

    async def take(self, key: int, title: str):
        self.deck.press_key(key)
        self.deck.release_key(key)  # a touch, not a hold
        return await self.active(title)

    def sent(self, service: str) -> list:
        return [body for _, name, body in self.ha.calls if name == service]

    async def asks(self, index: int, text: str, word: str) -> None:
        await self.column(index, text, "pending")
        assert self.window().columns[index].ask == word


ROOM = "room"


# --- thermostats ---


async def test_the_window_says_how_warm_it_is(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, mode="heat") as d:
        panel = await d.take(0, ROOM)
        assert panel.note == "19.5°"
        assert [c.name for c in panel.columns] == ["Temperature", "Mode", "Preset"]
        assert [c.value for c in panel.columns] == ["21°", "heat", "none"]


async def test_the_temperature_of_a_thermostat_that_is_off_is_set_without_switching_it_on(
    tmp_path, fake_ha
):
    async with House(tmp_path, fake_ha) as d:
        await d.take(1, ROOM)  # protected: the touch only takes the knobs
        d.deck.rotate_dial(0, 1)
        await d.column(0, "21.5°")
        assert fake_ha.calls == [
            ("climate", "set_temperature", {"entity_id": "climate.room", "temperature": 21.5})
        ]
        assert fake_ha.states["climate.room"]["state"] == "off"


async def test_a_mode_that_would_switch_it_on_waits_for_a_press(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(7, ROOM)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "PRESS")
        await d.quiet(0.4)  # longer than the pause after which lists are sent
        assert fake_ha.calls == []
        d.deck.press_dial(1)
        await d.column(1, "heat")
        assert fake_ha.calls == [
            ("climate", "set_hvac_mode", {"entity_id": "climate.room", "hvac_mode": "heat"})
        ]
        assert d.window().columns[1].ask == ""


async def test_turning_back_to_off_drops_the_question(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(1, ROOM)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "HOLD")
        d.deck.rotate_dial(1, 1)
        await d.column(1, "off")
        assert d.window().columns[1].ask == ""
        await d.quiet(0.4)
        assert fake_ha.calls == []


async def test_giving_the_knobs_back_drops_the_question(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(1, ROOM)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "HOLD")
        d.deck.press_key(WIDE_KEY)
        await d.plain()
        await d.take(1, ROOM)
        await d.column(1, "off")
        assert fake_ha.calls == []


async def test_on_a_protected_key_the_knob_has_to_be_held(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, hold_seconds=0.4) as d:
        await d.take(1, ROOM)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "HOLD")
        d.deck.press_dial(1)
        d.deck.release_dial(1)
        await d.quiet(0.6)
        assert fake_ha.calls == []
        assert d.window().columns[1].ask == "HOLD"  # still asking
        d.deck.press_dial(1)
        await d.column(1, "heat")
        assert d.sent("set_hvac_mode") == [{"entity_id": "climate.room", "hvac_mode": "heat"}]
        assert not d.sent("toggle")


async def test_turning_the_knob_while_holding_it_cancels_the_hold(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, hold_seconds=0.3) as d:
        await d.take(1, ROOM)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "HOLD")
        d.deck.press_dial(1)
        d.deck.rotate_dial(1, 1)
        await d.quiet(0.5)
        assert fake_ha.calls == []


async def test_pressing_another_knob_does_what_the_key_does_and_drops_the_question(
    tmp_path, fake_ha
):
    async with House(tmp_path, fake_ha) as d:
        await d.take(7, ROOM)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "PRESS")
        d.deck.press_dial(0)
        await d.called(1)
        await d.quiet(0.4)
        assert [name for _, name, _ in fake_ha.calls] == ["toggle"]
        assert d.window().columns[1].ask == ""


async def test_switching_off_by_the_mode_needs_no_press(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, mode="heat") as d:
        await d.take(0, ROOM)
        d.deck.rotate_dial(1, 1)
        await d.column(1, "off")
        assert d.sent("set_hvac_mode") == [{"entity_id": "climate.room", "hvac_mode": "off"}]


async def test_back_on_while_off_is_still_on_its_way_asks_again(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, mode="heat") as d:
        await d.take(0, ROOM)
        fake_ha.apply_services = False  # sent, not yet reported
        d.deck.rotate_dial(1, 1)
        await d.called(1)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "PRESS")


async def test_a_mode_chosen_while_on_is_not_sent_if_it_went_off_meanwhile(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, mode="heat", choice_seconds=1.0) as d:
        fake_ha.states["climate.room"]["attributes"]["hvac_modes"] = ["off", "heat", "cool"]
        await fake_ha.push(fake_ha.states["climate.room"])
        await d.take(0, ROOM)
        d.deck.rotate_dial(1, 1)
        await d.column(1, "cool", "pending")
        await fake_ha.change("climate.room", "off")
        await d.quiet(1.4)
        assert fake_ha.calls == []
        await d.column(1, "off")


# --- players ---


async def test_one_turn_of_the_track_knob_skips_one_track(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, choice_seconds=1.0) as d:
        await d.take(2, "music")
        await d.column(1, "Blue in Green")
        for _ in range(3):
            d.deck.rotate_dial(1, 1)
        await d.column(1, "Next ›", "pending")
        d.deck.rotate_dial(1, -1)  # still the same turn
        await d.column(1, "Blue in Green")
        assert [name for _, name, _ in fake_ha.calls] == ["media_next_track"]
        d.deck.rotate_dial(1, -1)
        await d.column(1, "‹ Previous", "pending")
        await d.called(2)
        assert fake_ha.calls[1][1] == "media_previous_track"


async def test_a_player_that_cannot_skip_is_left_alone(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(4, "tv")
        await d.column(1, "N/A", "unavailable")
        d.deck.rotate_dial(1, 1)
        await d.quiet()
        assert fake_ha.calls == []


async def test_a_player_that_is_off_says_so_and_gets_nothing(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, playing="off") as d:
        await d.take(3, "music")
        await d.column(0, "OFF", "unavailable")
        fake_ha.calls.clear()
        d.deck.rotate_dial(0, 1)
        await d.quiet()
        assert not d.sent("volume_set")


async def test_a_player_that_reports_late_keeps_what_was_asked(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, confirm_timeout=0.3) as d:
        await d.take(2, "music")
        fake_ha.apply_services = False
        d.deck.rotate_dial(0, 1)
        await d.column(0, "45%")
        d.deck.rotate_dial(0, 1)
        await d.column(0, "50%")
        await d.quiet(0.5)
        assert [body["volume_level"] for body in d.sent("volume_set")] == [0.45, 0.5]
        await d.column(0, "50%")  # and it is no error
        fake_ha.states["media_player.music"]["attributes"]["volume_level"] = 0.2
        await fake_ha.push(fake_ha.states["media_player.music"])
        await d.column(0, "50%")  # an older report does not take it back at once


async def test_the_source_is_sent_when_the_knob_rests(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(2, "music")
        d.deck.rotate_dial(2, 1)
        await d.column(2, "Desk")
        assert d.sent("select_source") == [{"entity_id": "media_player.music", "source": "Desk"}]


async def test_an_instrument_key_of_the_player_shows_the_volume_on_its_way(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(2, "music")
        fake_ha.apply_services = False
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: d.bridge._drawn[5].gauge[0] == "45%")


async def test_a_key_that_skips_only_takes_the_knobs_at_first_and_keeps_them(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(3, "music")
        await d.quiet()
        assert fake_ha.calls == []
        d.deck.press_key(3)
        await d.called(1)
        await d.quiet()
        assert fake_ha.calls[0][1] == "media_next_track"
        assert d.window() is not None


# --- the log and the diagnostics ---


async def test_the_name_of_a_source_is_not_written_in_the_log(tmp_path, fake_ha, caplog):
    caplog.set_level("INFO")
    async with House(tmp_path, fake_ha) as d:
        await d.take(2, "music")
        d.deck.rotate_dial(2, 1)
        await wait_until(lambda: "source of media_player.music" in caplog.text)
        await d.quiet()
        assert "Desk" not in caplog.text


def test_diagnostics_know_the_service_that_picks_a_source():
    line = "Failed media_player.select_source on media_player.music"
    masked = report.Masker().text(line)
    assert "media_player.select_source" in masked and "media_player.music" not in masked


async def test_the_editor_offers_and_saves_the_knobs_of_thermostats_and_players(tmp_path, fake_ha):
    for entity_id, state, attributes in (
        ("climate.room", "off", HEATER),
        ("media_player.tv", "on", TV),
        ("media_player.music", "idle", {"supported_features": 2048}),
    ):
        fake_ha.states[entity_id] = {
            "entity_id": entity_id,
            "state": state,
            "attributes": dict(attributes),
        }
    async with Site(fake_ha, tmp_path / "keys.yaml") as s:
        await s.sign_in()
        _, found = await send(s, "GET", "/api/entities")
        offered = {entity["id"]: entity["knobs"] for entity in found}
        assert offered["climate.room"] == ["temperature", "mode", "preset"]
        assert offered["media_player.tv"] == ["volume", "source"]
        assert offered["media_player.music"] == ["volume", "track", "source"]
        status, body = await put(
            s, "/api/keys/0", "home", entity="climate.room", knobs={"1": "mode"}
        )
        assert status == 200, body
        assert (await view(s))["keys"][0]["binding"]["knobs"] == {"1": "mode"}


# --- found in review ---


async def sources(d: House, names: list, **extra) -> None:
    state = d.ha.states["media_player.music"]
    state["attributes"] = state["attributes"] | {"source_list": names} | extra
    await d.ha.push(state)


async def test_the_source_shown_is_the_one_picked_even_if_the_list_moves(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, choice_seconds=1.0) as d:
        await d.take(2, "music")
        d.deck.rotate_dial(2, 1)
        await d.column(2, "Desk", "pending")
        await sources(d, ["Desk", "Phone", "Kitchen"])
        await d.column(2, "Desk")
        assert [body["source"] for body in d.sent("select_source")] == ["Desk"]


async def test_a_source_gone_before_it_is_sent_is_an_error_not_another_one(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, choice_seconds=1.0) as d:
        await d.take(2, "music")
        d.deck.rotate_dial(2, 1)
        await d.column(2, "Desk", "pending")
        await sources(d, ["Phone", "Kitchen"])
        await wait_until(lambda: d.window().columns[2].status == "error")
        assert not d.sent("select_source")


async def test_a_list_that_shrinks_while_a_source_is_held_breaks_nothing(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha) as d:
        await d.take(2, "music")
        fake_ha.apply_services = False
        d.deck.rotate_dial(2, 1)
        await d.called(1)
        await d.column(2, "Desk")
        await sources(d, ["Phone"], volume_level=0.7)
        await d.column(0, "70%")  # the change was taken in, whole
        await d.column(2, "Desk")


async def test_a_refused_skip_says_why_on_the_window(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, playing="idle") as d:
        await d.take(2, "music")
        d.ha.refusal = (400, "nothing to skip")
        d.deck.rotate_dial(1, 1)
        await wait_until(lambda: d.bridge.panel == Notice("music", "Nothing playing", True))


async def test_another_knob_does_not_drop_a_mode_being_held_for(tmp_path, fake_ha):
    async with House(tmp_path, fake_ha, hold_seconds=0.4) as d:
        await d.take(1, ROOM)
        d.deck.rotate_dial(1, -1)
        await d.asks(1, "heat", "HOLD")
        d.deck.press_dial(1)
        d.deck.press_dial(0)
        d.deck.release_dial(0)
        await d.column(1, "heat")
        assert [name for _, name, _ in fake_ha.calls] == ["set_hvac_mode"]


def test_a_long_name_leaves_the_temperature_on_the_title():
    def drawn(note: str) -> bytes:
        columns = (KnobColumn("—", mine=False),) * 3
        return KeyRenderer().render_knobs(
            "Thermostat of the far bedroom " * 3, "climate", columns, note=note
        )

    assert drawn("19.5°") != drawn("25°")


def test_diagnostics_still_mask_an_entity_whose_id_begins_with_select():
    assert "select_bedroom" not in report.Masker().text("input_boolean.select_bedroom is on")
