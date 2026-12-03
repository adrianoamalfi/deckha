"""The service step of the installer, run with a fake systemctl."""

import os
import subprocess
from pathlib import Path

import pytest

from deckha.bridge.config import BridgeConfig
from deckha.web.store import ConfigStore, KeyForm

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "systemd" / "enable-service.sh"
EXAMPLE = (ROOT / "examples" / "keys.yaml").read_text()
EDITED = EXAMPLE.replace("YOUR_LONG_LIVED_ACCESS_TOKEN", "not-a-real-token")
FIRST_RUN = (ROOT / "examples" / "first-run.yaml").read_text()


def run(tmp_path: Path, config: str):
    calls = tmp_path / "calls"
    systemctl = tmp_path / "systemctl"
    systemctl.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    systemctl.chmod(0o755)
    (tmp_path / "keys.yaml").write_text(config)
    result = subprocess.run(
        ["bash", str(SCRIPT), str(tmp_path / "keys.yaml")],
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=True,
    )
    return calls.read_text().splitlines() if calls.exists() else [], result.stdout


def test_a_configured_service_is_enabled_and_restarted(tmp_path):
    calls, output = run(tmp_path, EDITED)
    assert calls == ["enable deckha.service", "restart deckha.service"]
    assert "not-a-real-token" not in output


def test_a_new_installation_starts_and_points_to_the_web_editor(tmp_path):
    calls, output = run(tmp_path, FIRST_RUN)
    assert calls == ["enable deckha.service", "restart deckha.service"]
    assert ":8080" in output


def test_an_empty_configuration_is_left_off_with_the_next_step(tmp_path):
    calls, output = run(tmp_path, "")
    assert calls == []
    assert "sudo systemctl enable --now deckha" in output


def test_a_new_installation_gets_an_empty_deck_waiting_for_a_token(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(FIRST_RUN)
    config = BridgeConfig.load(path)
    assert not config.keys and not config.dials and not config.buttons
    with pytest.raises(ValueError):
        config.require_connection()
    assert 'cp examples/first-run.yaml "$CONFIG_DIR/keys.yaml"' in (ROOT / "install.sh").read_text()
    # The editor can complete this very file.
    store = ConfigStore(path)
    store.save_connection("http://ha.local:8123", "not-a-real-token", store.read().version)
    store.save_key(0, KeyForm(entity="light.desk"), store.read().version)
    assert BridgeConfig.load(path).keys[0].tap == {"entity": "light.desk"}


def test_the_installer_runs_the_service_step():
    assert (
        'bash systemd/enable-service.sh "$CONFIG_DIR/keys.yaml"'
        in (ROOT / "install.sh").read_text()
    )
