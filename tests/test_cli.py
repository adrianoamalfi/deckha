import asyncio
import os
import signal
import threading

import pytest

from deckha import cli
from deckha.ha.client import HAAuthError
from deckha.hid.detect import DeckInterface
from deckha.hid.fake import FakeDeck

CONFIG = """
home_assistant:
  url: "http://127.0.0.1:1"
  token: "secret-token-value"
keys: {}
"""


def run(monkeypatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["deckha", *args])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    return exit_info.value.code


def test_version(monkeypatch, capsys):
    assert run(monkeypatch, "--version") == 0
    assert "deckha 0.3.0" in capsys.readouterr().out


def test_missing_config_exits_1(monkeypatch, capsys, tmp_path):
    assert run(monkeypatch, "-c", str(tmp_path / "none.yaml")) == 1
    assert "config file not found" in capsys.readouterr().err


def test_running_without_a_deck_waits_and_stops_on_sigterm(monkeypatch, caplog, tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(CONFIG)
    monkeypatch.setattr("deckha.hid.device.find_decks", lambda: [])
    monkeypatch.setattr(cli, "_DECK_POLL_SECONDS", 0.05)
    timer = threading.Timer(0.4, os.kill, (os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        with caplog.at_level("INFO", logger="deckha.cli"):
            assert run(monkeypatch, "-c", str(path)) == 0
    finally:
        timer.cancel()

    messages = [r.getMessage() for r in caplog.records if r.name == "deckha.cli"]
    assert messages == ["No D200X found on USB: waiting for it to be connected"]  # said once
    assert "secret-token-value" not in caplog.text


class _Deck:
    """A deck that shows up after a number of looks."""

    def __init__(self, after: int):
        self.looks = 0
        self.after = after

    def available(self) -> bool:
        self.looks += 1
        return self.looks > self.after


async def test_wait_for_deck_returns_at_once_when_it_is_there(caplog):
    with caplog.at_level("INFO", logger="deckha.cli"):
        assert await cli._wait_for_deck(_Deck(0), asyncio.Event(), poll=0.01) is True
    assert caplog.records == []


async def test_wait_for_deck_says_so_once_and_again_when_it_arrives(caplog):
    deck = _Deck(after=3)
    with caplog.at_level("INFO", logger="deckha.cli"):
        assert await cli._wait_for_deck(deck, asyncio.Event(), poll=0.01) is True
    assert [r.getMessage() for r in caplog.records] == [
        "No D200X found on USB: waiting for it to be connected",
        "D200X found on USB",
    ]


async def test_wait_for_deck_gives_up_when_stopped():
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.05, stop.set)
    assert await cli._wait_for_deck(_Deck(after=10_000), stop, poll=0.01) is False


def test_detect_lists_interfaces_without_config(monkeypatch, capsys):
    monkeypatch.setattr(cli, "find_decks", lambda: [DeckInterface(b"x", 0, 12, 1, "ulanzi")])
    assert run(monkeypatch, "--detect") == 0
    assert "interface 0" in capsys.readouterr().out


def test_detect_without_deck_exits_1(monkeypatch, capsys):
    monkeypatch.setattr(cli, "find_decks", lambda: [])
    assert run(monkeypatch, "--detect") == 1
    assert "No D200X found" in capsys.readouterr().err


def test_deck_test_runs_without_config_and_prints_events(monkeypatch, capsys):
    class ScriptedDeck(FakeDeck):
        def open(self):
            info = super().open()
            threading.Timer(0.05, lambda: self.rotate_dial(2, 1)).start()
            return info

    deck = ScriptedDeck()
    monkeypatch.setattr(cli, "DeckDevice", lambda: deck)

    assert run(monkeypatch, "--test-deck", "--seconds", "0.3") == 0

    out = capsys.readouterr().out
    assert "dial_rotate" in out and "'dial': 2" in out
    assert sorted(deck.images) == list(range(13))
    assert not deck.connected


async def test_losing_the_deck_stops_the_daemon():
    class Bridge:
        deck = FakeDeck()
        stopped = False

        async def start(self):
            threading.Timer(0.02, lambda: self.deck.emit("disconnected", {"reason": "x"})).start()

        async def stop(self):
            self.stopped = True

    bridge = Bridge()
    assert await asyncio.wait_for(cli._run(bridge), 2) is True
    assert bridge.stopped


def test_wrong_token_exits_3_without_printing_it(monkeypatch, capsys, tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(CONFIG)

    class Bridge:
        deck = FakeDeck()

        def __init__(self, config):
            pass

        async def start(self):
            raise HAAuthError("Home Assistant rejected the access token.")

        async def stop(self):
            pass

    monkeypatch.setattr(cli, "DeckBridge", Bridge)

    assert run(monkeypatch, "-c", str(path)) == 3
    err = capsys.readouterr().err
    assert "rejected the access token" in err and "secret-token-value" not in err


def test_list_entities_prints_ids_and_names_only(monkeypatch, capsys, tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(CONFIG)

    async def fetch(url, token):
        return [
            {"entity_id": "light.desk", "state": "on", "attributes": {"friendly_name": "Desk"}},
            {"entity_id": "sensor.secret", "state": "1", "attributes": {}},
            {"entity_id": "switch.fan", "state": "off", "attributes": {}},
        ]

    monkeypatch.setattr(cli, "fetch_states", fetch)

    assert run(monkeypatch, "-c", str(path), "--list-entities") == 0
    assert capsys.readouterr().out.splitlines() == ["light.desk\tDesk", "switch.fan\t"]
