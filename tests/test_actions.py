import pytest

from deckha.bridge import actions


@pytest.mark.parametrize(
    ("domain", "service", "state", "changed", "expected"),
    [
        ("light", "toggle", "off", False, False),
        ("light", "toggle", "on", True, True),
        ("light", "turn_on", "on", False, True),
        ("light", "turn_off", "on", True, False),
        ("climate", "turn_on", "heat", False, True),
        ("cover", "close_cover", "closed", False, True),
        ("cover", "open_cover", "closed", False, False),
        ("scene", "turn_on", "unknown", False, True),
        ("automation", "trigger", "on", False, True),
    ],
)
def test_confirmation(domain, service, state, changed, expected):
    assert actions.is_confirmed(domain, service, state, changed) is expected


@pytest.mark.parametrize(
    ("domain", "service", "device_class", "refused"),
    [
        ("alarm_control_panel", "alarm_disarm", None, True),
        ("lock", "unlock", None, True),
        ("lock", "lock", None, False),
        ("cover", "set_cover_position", "gate", True),
        ("cover", "close_cover", "garage", False),
        ("cover", "toggle", "blind", False),
        ("valve", "toggle", None, True),
        ("light", "toggle", None, False),
    ],
)
def test_risky_actions(domain, service, device_class, refused):
    state = {"state": "off", "attributes": {"device_class": device_class}}
    assert bool(actions.risk(domain, service, state)) is refused
