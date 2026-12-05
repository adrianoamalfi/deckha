"""Telling afterwards whether a gesture arrived, and why it did nothing."""

import time

from conftest import wait_until
from deckha.bridge import health
from test_device import make_deck
from test_pages import Deck


def said(caplog) -> list[str]:
    return [record.getMessage() for record in caplog.records]


async def test_a_gesture_on_a_control_with_nothing_assigned_is_written(tmp_path, fake_ha, caplog):
    async with Deck(tmp_path, fake_ha) as d:
        with caplog.at_level("INFO", logger="deckha.bridge.core"):
            d.deck.press_key(9)
            d.deck.press_dial(2)
            d.deck.rotate_dial(2, 1)
            await wait_until(lambda: len([t for t in said(caplog) if "nothing" in t]) == 3)
        assert "Ignored key 9: nothing assigned to it on this page" in said(caplog)
        assert "Ignored press of knob 2: nothing assigned to it on this page" in said(caplog)
        assert "Ignored turn of knob 2: nothing assigned to it on this page" in said(caplog)


async def test_a_knob_turned_on_and_on_writes_one_line(tmp_path, fake_ha, caplog):
    async with Deck(tmp_path, fake_ha) as d:
        with caplog.at_level("INFO", logger="deckha.bridge.core"):
            for _ in range(20):
                d.deck.rotate_dial(2, 1)
            await wait_until(lambda: d.bridge.inputs == 20)
        assert len([t for t in said(caplog) if "turn of knob 2" in t]) == 1


async def test_a_gesture_spent_on_waking_the_screen_is_written(tmp_path, fake_ha, caplog):
    async with Deck(tmp_path, fake_ha, wake_seconds=0.5) as d:
        d.bridge._deaf_until = d.bridge._loop.time() + 5
        with caplog.at_level("INFO", logger="deckha.bridge.core"):
            d.deck.press_key(0)
            await wait_until(lambda: "Ignored key 0: the screen was waking up" in said(caplog))
        assert not fake_ha.calls


async def test_the_health_line_tells_what_came_from_the_deck(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        assert "deck reports 0, inputs 0 (none yet)" in health.line(d.bridge, 60, None)
        d.deck.reports = 7
        d.deck.press_key(9)
        await wait_until(lambda: d.bridge.inputs == 1)
        d.bridge.last_input -= 1800
        text = health.line(d.bridge, 3600, 81)
        assert "deck reports 7, inputs 1 (last 30 min ago)" in text
        assert text.endswith("memory 81 MB")


def test_every_report_is_counted_and_unknown_ones_are_written_sparingly(caplog):
    deck, channels = make_deck()
    deck.open()
    try:
        with caplog.at_level("INFO", logger="deckha.hid.device"):
            for _ in range(5):
                channels[0].incoming.put(b"\x7c\x7c\x09\x99\x01\x00\x00\x00\xab" + bytes(20))
            deadline = time.monotonic() + 2
            while deck.reports < 5 and time.monotonic() < deadline:
                time.sleep(0.01)
    finally:
        deck.close()
    assert deck.reports == 5
    written = [t for t in said(caplog) if "Unknown report" in t]
    assert len(written) == 1 and "7c7c0999" in written[0]


async def test_a_knob_turned_while_home_assistant_is_away_is_written(tmp_path, fake_ha, caplog):
    async with Deck(tmp_path, fake_ha) as d:
        d.bridge.ha.online = False
        with caplog.at_level("INFO", logger="deckha.bridge.core"):
            d.deck.rotate_dial(0, 1)
            d.deck.press_key(13)
            await wait_until(lambda: d.bridge.inputs == 2)
        assert "Ignored turn of knob 0: its value cannot be read now" in said(caplog)
        assert "Ignored wide window: it has nothing else to show" in said(caplog)
