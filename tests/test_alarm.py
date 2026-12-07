"""Alarm panels: the modes, the disarming that needs a hold, and the code kept apart."""

import asyncio
import json
import stat

import pytest

from deckha import report
from deckha.bridge import actions
from deckha.bridge.codes import AlarmCodes, CodeStoreError
from deckha.bridge.config import BridgeConfig
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck
from test_bridge import TOKEN, toggle

PANEL = "alarm_control_panel.house"


@pytest.fixture
def panel(fake_ha):
    fake_ha.states[PANEL] = {
        "entity_id": PANEL,
        "state": "disarmed",
        "attributes": {"code_format": "number", "friendly_name": "House"},
    }
    return fake_ha


def test_the_modes_are_offered_and_only_disarming_needs_a_hold():
    services = [service for service, _ in actions.CHOICES["alarm_control_panel"]]
    assert {"alarm_arm_home", "alarm_arm_night", "alarm_disarm", "alarm_trigger"} <= set(services)
    for service in ("", "alarm_arm_home", "alarm_arm_night", "alarm_arm_vacation"):
        assert not actions.risk("alarm_control_panel", service or "alarm_arm_away", {})
    for service in ("alarm_disarm", "alarm_trigger"):
        assert actions.risk("alarm_control_panel", service, {})


@pytest.mark.parametrize(
    ("service", "state", "changed", "done"),
    [
        ("alarm_arm_home", "armed_home", False, True),
        ("alarm_arm_home", "armed_away", False, False),
        ("alarm_arm_away", "arming", True, False),
        ("alarm_trigger", "pending", True, False),
        ("alarm_unknown", "armed_home", True, False),
        ("alarm_arm_night", "disarmed", False, False),
        ("alarm_disarm", "disarmed", True, True),
        ("alarm_disarm", "armed_home", False, False),
        ("alarm_trigger", "triggered", True, True),
    ],
)
def test_the_state_shows_the_command_done(service, state, changed, done):
    assert actions.is_confirmed("alarm_control_panel", service, state, changed) is done


def test_a_code_is_kept_apart_and_for_its_owner_only(tmp_path):
    codes = AlarmCodes(tmp_path)
    assert not codes.has(PANEL)
    codes.set(PANEL, "1234")
    assert codes.get(PANEL) == "1234"
    assert stat.S_IMODE(codes.path.stat().st_mode) == 0o600
    assert json.loads(codes.path.read_text()) == {PANEL: "1234"}
    codes.clear(PANEL)
    assert codes.get(PANEL) is None
    for bad in ("", " 12", "x" * 33, "12\n"):
        with pytest.raises(ValueError, match="code"):
            codes.set(PANEL, bad)


@pytest.mark.parametrize("broken", ["[1, 2", "[1]", '{"alarm_control_panel.house": 1}'])
def test_a_broken_codes_file_is_preserved(tmp_path, broken):
    codes = AlarmCodes(tmp_path)
    codes.path.write_text(broken)
    with pytest.raises(CodeStoreError, match="alarm code file"):
        codes.get(PANEL)
    with pytest.raises(CodeStoreError):
        codes.set(PANEL, "4321")
    with pytest.raises(CodeStoreError):
        codes.clear(PANEL)
    assert codes.path.read_text() == broken


async def test_a_press_sends_the_code_and_the_key_names_the_mode(panel, tmp_path):
    AlarmCodes(tmp_path).set(PANEL, "4321")
    key = toggle(PANEL, service="alarm_arm_home")
    config = BridgeConfig(
        ha_url=panel.url, ha_token=TOKEN, brightness=60, keys={0: key}, directory=tmp_path
    )
    bridge = DeckBridge(config, deck=FakeDeck(), confirm_timeout=0.3, retry_initial=0.02)
    await bridge.start()
    try:
        await asyncio.sleep(0.3)
        assert bridge.views[0] == "off"
        bridge._press(bridge._control("key", 0), key.tap)
        await asyncio.sleep(0.3)
        assert panel.calls[-1][:2] == ("alarm_control_panel", "alarm_arm_home")
        assert panel.calls[-1][2]["code"] == "4321"
    finally:
        await bridge.stop()


def test_the_key_word_is_the_mode():
    from deckha.renderer import tokens

    assert tokens.word("alarm_control_panel", "on", actions.ALARM_WORDS["armed_night"]) == "NIGHT"
    assert tokens.word("alarm_control_panel", "off") == "DISARMED"


# --- the editor ---

from test_web import Site  # noqa: E402
from test_web_controls import send  # noqa: E402


async def test_the_editor_sets_the_code_without_ever_showing_it(panel, tmp_path):
    async with Site(panel, tmp_path / "keys.yaml") as s:
        status, _ = await send(s, "PUT", f"/api/alarm-codes/{PANEL}", {"code": "9876"})
        assert status == 401
        await s.sign_in()
        _, found = await send(s, "GET", "/api/entities")
        entity = next(one for one in found if one["id"] == PANEL)
        assert entity["code"] == {"needed": True, "format": "number", "set": False}
        assert {one["service"] for one in entity["actions"]} >= {"alarm_disarm", "alarm_arm_night"}
        assert next(one for one in entity["actions"] if one["service"] == "alarm_disarm")["risk"]

        status, body = await send(s, "PUT", f"/api/alarm-codes/{PANEL}", {"code": "9876"})
        assert status == 200, body
        _, found = await send(s, "GET", "/api/entities")
        entity = next(one for one in found if one["id"] == PANEL)
        assert entity["code"]["set"] is True
        assert "9876" not in json.dumps(found)
        assert "9876" not in (tmp_path / "keys.yaml").read_text()
        async with s.http.get("/api/backup") as reply:
            assert b"9876" not in await reply.read()

        status, _ = await send(s, "PUT", f"/api/alarm-codes/{PANEL}", {"code": " "})
        assert status == 400
        status, _ = await send(s, "PUT", f"/api/alarm-codes/{PANEL}", {"code": 12})
        assert status == 400
        status, _ = await send(s, "DELETE", f"/api/alarm-codes/{PANEL}")
        assert status == 200
        assert not AlarmCodes(tmp_path).has(PANEL)


async def test_a_triggered_alarm_shows_red_with_its_word(panel, tmp_path):
    panel.states[PANEL]["state"] = "triggered"
    key = toggle(PANEL)
    config = BridgeConfig(ha_url=panel.url, ha_token=TOKEN, brightness=60, keys={0: key})
    bridge = DeckBridge(config, deck=FakeDeck(), retry_initial=0.02)
    await bridge.start()
    try:
        await asyncio.sleep(0.3)
        assert bridge.views[0] == "error"
    finally:
        await bridge.stop()


async def test_a_refusal_that_quotes_the_code_is_not_logged(panel, tmp_path, caplog):
    AlarmCodes(tmp_path).set(PANEL, "4321")
    panel.refusal = (400, "Invalid code 4321")
    key = toggle(PANEL, service="alarm_arm_home")
    config = BridgeConfig(
        ha_url=panel.url, ha_token=TOKEN, brightness=60, keys={0: key}, directory=tmp_path
    )
    bridge = DeckBridge(config, deck=FakeDeck(), confirm_timeout=0.3, retry_initial=0.02)
    await bridge.start()
    try:
        await asyncio.sleep(0.3)
        bridge._press(bridge._control("key", 0), key.tap)
        await asyncio.sleep(0.3)
        assert "HTTP 400" in caplog.text
        assert "4321" not in caplog.text
    finally:
        await bridge.stop()


def test_the_diagnostics_neither_show_a_code_nor_point_at_it():
    mask = report.Masker()
    written = report.setup(
        {"keys": {0: {"tap": {"entity": PANEL, "code": 4321}}}},
        mask,
    )
    assert "4321" not in written


async def test_a_code_that_cannot_be_written_is_said(panel, tmp_path, monkeypatch):
    def refused(*_):
        raise OSError("read only")

    monkeypatch.setattr(AlarmCodes, "_write", refused)
    async with Site(panel, tmp_path / "keys.yaml") as s:
        await s.sign_in()
        status, body = await send(s, "PUT", f"/api/alarm-codes/{PANEL}", {"code": "9876"})
        assert status == 500 and "could not be written" in body["error"]
