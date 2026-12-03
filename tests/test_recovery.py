"""Staying alive: the service watchdog, the health line, the logs and the report of a long run."""

import asyncio
import os
import signal
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from conftest import wait_until
from deckha import cli
from deckha.bridge import health, watchdog
from deckha.ha.client import HAClient
from deckha.hid.detect import DeckInterface
from deckha.hid.device import PROTOCOL_INTERFACE, DeckDevice
from test_pages import Deck

ROOT = Path(__file__).parent.parent


@pytest.fixture
def notify_socket():
    # A short folder: the address of a unix socket has little room.
    with tempfile.TemporaryDirectory() as folder:
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        listener.bind(f"{folder}/notify")
        listener.setblocking(False)
        yield listener, f"{folder}/notify"
        listener.close()


def received(listener) -> list[bytes]:
    found = []
    while True:
        try:
            found.append(listener.recv(100))
        except BlockingIOError:
            return found


def test_without_a_service_manager_there_is_no_watchdog():
    assert watchdog.from_environment({}) is None
    assert watchdog.from_environment({"NOTIFY_SOCKET": "/x"}) is None
    assert watchdog.from_environment({"NOTIFY_SOCKET": "/x", "WATCHDOG_USEC": "soon"}) is None


def test_the_service_manager_is_told_twice_as_often_as_it_asks():
    found = watchdog.from_environment({"NOTIFY_SOCKET": "/x", "WATCHDOG_USEC": "30000000"})
    assert found.every == 15


async def test_it_is_told_only_while_all_is_well(notify_socket):
    listener, address = notify_socket
    well = [True]
    task = asyncio.create_task(watchdog.Watchdog(address, 0.01).run(lambda: well[0]))
    try:
        await wait_until(lambda: b"WATCHDOG=1" in received(listener))
        well[0] = False
        await asyncio.sleep(0.03)
        received(listener)
        await asyncio.sleep(0.05)
        assert received(listener) == []
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_a_bridge_that_stopped_drawing_is_not_well(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        assert d.bridge.healthy()
        d.deck.silent_for = 60.0  # the USB thread is stuck
        assert not d.bridge.healthy()
        d.deck.silent_for = 0.0
        real = d.bridge._painter
        d.bridge._painter = asyncio.create_task(asyncio.sleep(0))
        await d.bridge._painter
        assert not d.bridge.healthy()
        d.bridge._painter = real


def test_a_write_that_never_returns_shows_as_silence():
    release = threading.Event()

    class Channel:
        stuck = False

        def read(self):
            return b""

        def write(self, data):
            if self.stuck:
                release.wait(5)
            return len(data)

        def close(self):
            pass

    channel = Channel()
    interface = DeckInterface(
        path=b"x", interface=PROTOCOL_INTERFACE, usage_page=0, usage=0, product="fake"
    )
    deck = DeckDevice(find=lambda: [interface], opener=lambda path: channel, clock_interval=0.01)
    assert deck.silence() == 0
    deck.open()
    try:
        threading.Event().wait(0.1)
        assert deck.silence() < 0.08
        channel.stuck = True
        threading.Event().wait(0.3)
        assert deck.silence() > 0.2
    finally:
        release.set()
        deck.close()
    assert deck.silence() == 0


async def test_the_running_service_feeds_the_watchdog(
    tmp_path, fake_ha, notify_socket, monkeypatch
):
    listener, address = notify_socket
    monkeypatch.setenv("NOTIFY_SOCKET", address)
    monkeypatch.setenv("WATCHDOG_USEC", "20000")
    d = Deck(tmp_path, fake_ha)
    running = asyncio.create_task(cli._run(d.bridge))
    try:
        await wait_until(lambda: b"WATCHDOG=1" in received(listener))
    finally:
        os.kill(os.getpid(), signal.SIGTERM)
        await running


async def test_losing_home_assistant_is_counted_in_the_health_line(tmp_path, fake_ha):
    async with Deck(tmp_path, fake_ha) as d:
        assert "Home Assistant online, connections lost: 0" in health.line(d.bridge, 7200, 81)
        await fake_ha.drop_connections()
        await wait_until(lambda: d.bridge.ha_losses == 1)
        text = health.line(d.bridge, 7200, 81)
        assert text.startswith("Health: up 2.0 h") and "connections lost: 1" in text
        assert text.endswith("memory 81 MB")
        assert "memory" not in health.line(d.bridge, 60, None)


async def test_the_health_line_is_written_regularly(tmp_path, fake_ha, caplog):
    async with Deck(tmp_path, fake_ha) as d:
        with caplog.at_level("INFO", logger="deckha.bridge.health"):
            task = asyncio.create_task(health.report(d.bridge, every=0.01))
            await wait_until(lambda: sum("Health:" in r.message for r in caplog.records) >= 2)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def test_the_unit_restarts_a_frozen_service_and_confines_it():
    unit = (ROOT / "systemd" / "deckha.service").read_text().splitlines()
    for line in (
        "WatchdogSec=30",
        "Restart=always",
        "NoNewPrivileges=true",
        "ProtectSystem=strict",
        "ReadWritePaths=/etc/deckha",
        "ProtectHome=true",
        "CapabilityBoundingSet=",
        "DevicePolicy=closed",
        "DeviceAllow=char-hidraw rw",
        "SystemCallFilter=@system-service",
    ):
        assert line in unit
    assert "PrivateDevices=true" not in unit  # it would hide the deck


def test_keeping_logs_on_disk_is_asked_for_and_bounded():
    installer = (ROOT / "install.sh").read_text()
    assert "--keep-logs" in installer
    assert "systemd/journald-deckha.conf" in installer
    settings = (ROOT / "systemd" / "journald-deckha.conf").read_text()
    assert "Storage=persistent" in settings and "SystemMaxUse=50M" in settings


LOG = """\
2026-12-03T10:00:00 deckpi deckha[1]: [WARNING] deckha.bridge.core: Home Assistant offline
2026-12-03T10:00:09 deckpi deckha[1]: [ERROR] deckha.bridge.core: Cannot draw key 3: x
2026-12-03T10:00:10 deckpi systemd[1]: deckha.service: Watchdog timeout (limit 30s)!
2026-12-03T10:00:15 deckpi systemd[1]: deckha.service: Scheduled restart job, \
restart counter is at 1.
2026-12-03T10:05:00 deckpi kernel: hwmon hwmon1: Undervoltage detected!
2026-12-03T10:06:00 deckpi kernel: usb 1-1.3: USB disconnect, device number 9
2026-12-03T11:00:00 deckpi deckha[2]: [INFO] deckha.bridge.health: Health: up 1.0 h, memory 80 MB
"""


def test_a_long_run_is_summed_up_from_the_logs(tmp_path):
    journalctl = tmp_path / "journalctl"
    journalctl.write_text(f"#!/bin/sh\ncat <<'END'\n{LOG}END\n")
    journalctl.chmod(0o755)
    done = subprocess.run(
        ["bash", str(ROOT / "systemd" / "soak-report.sh"), "2026-12-03 09:00"],
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for expected in (
        "Service restarts: 1",
        "Watchdog timeouts: 1",
        "Errors: 1",
        "Home Assistant lost: 1",
        "Undervoltage: 1",
        "USB disconnects: 1",
        "Health: up 1.0 h, memory 80 MB",
    ):
        assert expected in done


def test_a_returning_home_assistant_is_looked_for_at_least_every_ten_seconds():
    assert HAClient("http://ha.local:8123", "not-a-real-token")._retry_max == 10
