"""Orders from Home Assistant, carried out on the deck."""

import asyncio
import logging

import pytest

from conftest import TOKEN, wait_until
from deckha.bridge.config import HOME
from deckha.bridge.core import HANotice
from deckha.hid.layout import WIDE_KEY
from test_pages import BODY, Deck

TICK = 0.002  # minutes: 120 ms


def body(extra: str = "") -> str:
    return "brightness: 80\n" + BODY + "window: {views: [clock]}\n" + extra


class Ordered(Deck):
    def __init__(self, tmp_path, ha, extra="", text=None, **timing):
        timing = {"rest_grace": 0.15, "use_seconds": 0.15, "wake_seconds": 0.1,
                  "name_seconds": 0.05} | timing  # fmt: skip
        super().__init__(tmp_path, ha, body(extra) if text is None else text, **timing)
        self.ha = ha

    async def __aenter__(self):
        await super().__aenter__()
        await wait_until(lambda: self.ha.command_sockets or not self.ha.admin)
        return self

    async def order(self, command: str, **data) -> None:
        await self.ha.command({"command": command, **data})

    def notice(self) -> str | None:
        shown = self.bridge.panel
        return shown.title if isinstance(shown, HANotice) else None


# --- notices ---


async def test_a_notice_is_shown_and_pressing_it_answers(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("notify", title="Washer", message="Finished", id="washer")
        await wait_until(lambda: d.notice() == "Washer")
        d.deck.press_key(WIDE_KEY)
        await wait_until(lambda: d.notice() is None)
        await wait_until(lambda: fake_ha.events)
        assert fake_ha.events == [
            ("deckha_event", {"type": "notice_pressed", "id": "washer", "title": "Washer"})
        ]
        assert fake_ha.calls == []


async def test_a_notice_leaves_by_itself_without_answering(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("notify", title="Soon gone", seconds=0.15)
        await wait_until(lambda: d.notice() == "Soon gone")
        await wait_until(lambda: d.notice() is None)
        assert fake_ha.events == []


async def test_the_latest_notice_is_seen_and_the_one_before_comes_back(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("notify", title="One", id="a", seconds=0)
        await d.order("notify", title="Two", id="b", seconds=0)
        await wait_until(lambda: d.notice() == "Two")
        await d.order("dismiss", id="b")
        await wait_until(lambda: d.notice() == "One")
        await d.order("notify", title="One again", id="a", seconds=0)  # replaces it
        await wait_until(lambda: d.notice() == "One again")
        await d.order("dismiss")
        await wait_until(lambda: d.notice() is None)


async def test_only_five_notices_are_kept(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        for number in range(8):
            await d.order("notify", title=f"N{number}", seconds=0)
        await wait_until(lambda: d.notice() == "N7")
        assert len(d.bridge.notices) == 5


async def test_the_sign_in_code_and_a_knob_come_before_a_notice(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha, panel_seconds=0.2) as d:
        await d.order("notify", title="Washer", seconds=0)
        await wait_until(lambda: d.notice())
        d.bridge.show_code("123456", 0.2)
        await wait_until(lambda: d.notice() is None)
        await wait_until(lambda: d.notice())
        d.deck.rotate_dial(0, 1)
        await wait_until(lambda: d.notice() is None)
        d.deck.press_key(WIDE_KEY)  # done with the knob: the notice is still there
        await wait_until(lambda: d.notice())
        assert fake_ha.events == []


async def test_a_notice_wakes_a_dark_deck_and_the_first_press_only_wakes(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 0}}\n"
    async with Ordered(tmp_path, fake_ha, extra) as d:
        await wait_until(lambda: d.deck.brightness == 0)
        await d.order("notify", title="Door", seconds=0)
        await wait_until(lambda: d.deck.brightness == 80 and d.notice())
        await wait_until(lambda: d.deck.brightness == 0)
        d.deck.press_key(WIDE_KEY)
        await wait_until(lambda: d.deck.brightness == 80)
        await asyncio.sleep(0.05)
        assert d.notice() == "Door" and fake_ha.events == []


async def test_a_quiet_notice_leaves_the_screen_alone(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 0}}\n"
    async with Ordered(tmp_path, fake_ha, extra) as d:
        await wait_until(lambda: d.deck.brightness == 0)
        await d.order("notify", title="Door", wake=False)
        await wait_until(lambda: d.notice())
        assert d.deck.brightness == 0


# --- pages ---


async def test_an_ordered_page_stays(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("page", page="other")
        await d.on("other", 4)


async def test_a_visit_ends_and_the_deck_goes_back(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha, sub_seconds=0.1) as d:
        await d.order("page", page="media", seconds=0.4)
        await d.on("media", 0, 1)
        await asyncio.sleep(0.25)
        assert d.bridge.page == "media"  # the sub-page does not time out during the visit
        await d.on(HOME, 0, 1, 2)


async def test_an_ordered_page_waits_for_the_fingers(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha, use_seconds=0.3) as d:
        d.deck.press_key(4)
        await asyncio.sleep(0.02)
        await d.order("page", page="other")
        await asyncio.sleep(0.15)
        assert d.bridge.page == HOME
        await d.on("other", 4)


async def test_who_leaves_a_visit_is_not_dragged_back(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("page", page="other", seconds=0.5)
        await d.on("other", 4)
        d.deck.press_button(1)
        await wait_until(lambda: d.bridge.page == "third")
        await asyncio.sleep(0.6)
        assert d.bridge.page == "third"


async def test_rules_wait_for_the_end_of_a_visit(tmp_path, fake_ha):
    fake_ha.states["binary_sensor.door"] = {
        "entity_id": "binary_sensor.door", "state": "off", "attributes": {}
    }  # fmt: skip
    extra = "auto_pages:\n  - {entity: binary_sensor.door, page: third}\n"
    async with Ordered(tmp_path, fake_ha, extra) as d:
        await d.order("page", page="other", seconds=0.4)
        await d.on("other", 4)
        await fake_ha.change("binary_sensor.door", "on")
        await asyncio.sleep(0.2)
        assert d.bridge.page == "other"
        await wait_until(lambda: d.bridge.page == "third")
        await fake_ha.change("binary_sensor.door", "off")
        await d.on(HOME, 0, 1, 2)


async def test_a_page_wakes_only_when_asked(tmp_path, fake_ha):
    extra = f"standby: {{after: {TICK}, dim: 0}}\n"
    async with Ordered(tmp_path, fake_ha, extra) as d:
        await wait_until(lambda: d.deck.brightness == 0)
        await d.order("page", page="other")
        await wait_until(lambda: d.bridge.page == "other")
        assert d.deck.brightness == 0
        await d.order("page", page="home", wake=True)
        await wait_until(lambda: d.deck.brightness == 80 and d.bridge.page == HOME)


# --- keys ---


async def test_a_key_is_marked_until_it_is_pressed(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        plain = d.bridge.picture(0)
        await d.order("highlight", key=0, seconds=0)
        await wait_until(lambda: d.bridge.picture(0) != plain)
        d.deck.press_key(0)
        await wait_until(lambda: fake_ha.calls)
        await wait_until(lambda: not d.bridge.marks)


async def test_a_mark_expires_and_can_be_cleared(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("highlight", key=0, seconds=0.1)
        await wait_until(lambda: d.bridge.marks)
        await wait_until(lambda: not d.bridge.marks)
        await d.order("highlight", key=0, seconds=0)
        await d.order("highlight", key=4, page="other", seconds=0)
        await wait_until(lambda: len(d.bridge.marks) == 2)
        await d.order("clear", page="other")
        await wait_until(lambda: list(d.bridge.marks) == [(HOME, 0)])
        await d.order("clear")
        await wait_until(lambda: not d.bridge.marks)


async def test_a_mark_on_another_page_is_there_on_arriving(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        plain = d.bridge.picture(4, "other")
        await d.order("highlight", key=4, page="other", seconds=0)
        await wait_until(lambda: d.bridge.picture(4, "other") != plain)
        d.deck.press_key(4)  # empty on this page: the mark elsewhere stays
        await asyncio.sleep(0.05)
        assert d.bridge.marks


# --- the screen ---


@pytest.mark.parametrize("extra", ["", "standby: {after: 10}\n"])
async def test_the_screen_is_put_to_rest_and_woken(tmp_path, fake_ha, extra):
    async with Ordered(tmp_path, fake_ha, extra) as d:
        await d.order("rest")
        await wait_until(lambda: d.deck.brightness == 0)
        await d.order("wake")
        await wait_until(lambda: d.deck.brightness == 80)
        await d.order("rest", level=10)
        await wait_until(lambda: d.deck.brightness == 10)
        d.deck.press_key(0)  # dimmed: it wakes and acts
        await wait_until(lambda: d.deck.brightness == 80 and fake_ha.calls)


async def test_the_first_touch_only_wakes_a_screen_put_out(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("rest")
        await wait_until(lambda: d.deck.brightness == 0)
        d.deck.press_key(0)
        await wait_until(lambda: d.deck.brightness == 80)
        await asyncio.sleep(0.05)
        assert fake_ha.calls == []


async def test_a_notice_ends_an_ordered_rest(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("rest")
        await wait_until(lambda: d.deck.brightness == 0)
        await d.order("notify", title="Door")
        await wait_until(lambda: d.deck.brightness == 80)


async def test_stopping_leaves_the_screen_lit(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("rest")
        await wait_until(lambda: d.deck.brightness == 0)
    assert d.deck.brightness == 80


# --- what can go wrong ---


async def test_a_bad_order_does_nothing_and_says_why(tmp_path, fake_ha, caplog):
    async with Ordered(tmp_path, fake_ha) as d:
        with caplog.at_level(logging.WARNING):
            await d.order("page", page="nowhere")
            await d.order("highlight", key="1_4")  # an empty place
            await fake_ha.command("rubbish")
            await d.order("notify", title="Still listening")
            await wait_until(lambda: d.notice() == "Still listening")
        said = caplog.text
        assert "no page named 'nowhere'" in said and "no key there" in said
        assert "event_data" in said and TOKEN not in said
        assert d.bridge.page == HOME and not d.bridge.marks


async def test_without_an_administrator_the_rest_still_works(tmp_path, fake_ha, caplog):
    fake_ha.admin = False
    with caplog.at_level(logging.WARNING):
        async with Ordered(tmp_path, fake_ha) as d:
            assert d.bridge.ha.commands is False
            d.deck.press_key(0)
            await wait_until(lambda: fake_ha.calls)
            await wait_until(lambda: d.bridge.views.get(0) == "on")
    assert "administrator" in caplog.text


async def test_an_answer_that_cannot_be_sent_is_only_logged(tmp_path, fake_ha, caplog):
    async with Ordered(tmp_path, fake_ha) as d:
        await d.order("notify", title="Door", seconds=0)
        await wait_until(lambda: d.notice())
        fake_ha.admin = False
        with caplog.at_level(logging.WARNING):
            d.deck.press_key(WIDE_KEY)
            await wait_until(lambda: "Cannot answer" in caplog.text)
        d.deck.press_key(0)  # still running, and not taken for a bad token
        await wait_until(lambda: fake_ha.calls)
        assert d.bridge.problem is None


async def test_orders_arrive_again_after_reconnecting(tmp_path, fake_ha):
    async with Ordered(tmp_path, fake_ha) as d:
        await fake_ha.drop_connections()
        await wait_until(lambda: fake_ha.command_sockets and d.bridge.ha.online)
        await d.order("notify", title="Back")
        await wait_until(lambda: d.notice() == "Back")
