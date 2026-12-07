"""The host's state, the log and the restart, in the editor."""

import logging

import pytest

from conftest import wait_until
from deckha import report, system
from test_web import Site
from test_web_controls import send


@pytest.fixture
def site(fake_ha, tmp_path):
    return Site(fake_ha, tmp_path / "keys.yaml")


def pi(root):
    for name, text in {
        "proc/meminfo": (
            "MemTotal: 1000 kB\nMemAvailable: 400 kB\nSwapTotal: 100 kB\nSwapFree: 90 kB\n"
        ),
        "proc/uptime": "3600.5 100.0\n",
        "proc/loadavg": "0.50 0.25 0.10 1/100 123\n",
        "proc/net/route": (
            "Iface\tDestination\tGateway\tFlags\n"
            "eth0\t00000000\t010200C0\t0003\neth0\t0000C0C0\t00000000\t0001\n"
        ),
        "etc/resolv.conf": "nameserver 127.0.0.53\n",
        "run/systemd/resolve/resolv.conf": "nameserver 192.0.2.1\nnameserver 9.9.9.9\n",
        "etc/os-release": 'PRETTY_NAME="Test OS 1"\n',
        "proc/device-tree/model": "Raspberry Pi 3 Model B\0",
        "sys/class/thermal/thermal_zone0/temp": "48312\n",
        "sys/class/hwmon/hwmon0/name": "rpi_volt\n",
        "sys/class/hwmon/hwmon0/in0_lcrit_alarm": "1\n",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_the_host_is_read_from_proc_and_sys(tmp_path):
    found = system.status(pi(tmp_path), [str(tmp_path)])
    assert found["memory"] == {
        "total": 1024000,
        "available": 409600,
        "swapTotal": 102400,
        "swapFree": 92160,
    }
    assert found["uptime"] == 3600
    assert found["load"] == [0.5, 0.25, 0.1]
    assert found["temperature"] == 48.312
    assert found["underVoltage"] is True
    assert found["model"] == "Raspberry Pi 3 Model B"
    assert found["os"] == "Test OS 1"
    assert found["network"]["gateway"] == "192.0.2.1"
    assert found["network"]["dns"] == ["192.0.2.1", "9.9.9.9"]
    assert found["disks"][0]["path"] == str(tmp_path)


def test_what_cannot_be_read_is_left_out(tmp_path):
    found = system.status(tmp_path)
    assert found["memory"] is None and found["uptime"] is None and found["load"] is None
    assert found["temperature"] is None and found["underVoltage"] is None
    assert found["network"]["gateway"] is None and found["network"]["dns"] == []


def test_a_stub_resolver_alone_is_not_a_dns_server(tmp_path):
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/resolv.conf").write_text("nameserver 127.0.0.53\n")
    assert system.dns(tmp_path) == []


def test_interfaces_with_an_address_are_listed(tmp_path, monkeypatch):
    for name in ("lo", "eth0", "wlan0"):
        (tmp_path / "sys/class/net" / name).mkdir(parents=True)
    (tmp_path / "sys/class/net/eth0/address").write_text("aa:bb:cc:dd:ee:ff\n")
    (tmp_path / "sys/class/net/eth0/operstate").write_text("up\n")
    answers = {("eth0", system._SIOCGIFADDR): "192.0.2.131",
               ("eth0", system._SIOCGIFNETMASK): "255.255.255.0"}  # fmt: skip
    monkeypatch.setattr(system, "_ioctl", lambda name, request: answers.get((name, request)))
    assert system.addresses(tmp_path) == [
        {
            "name": "eth0",
            "address": "192.0.2.131",
            "prefix": 24,
            "mac": "aa:bb:cc:dd:ee:ff",
            "up": True,
        }
    ]


def test_the_real_ioctl_answers_none_for_an_unknown_interface():
    assert system._ioctl("nonexistent0", system._SIOCGIFADDR) is None


@pytest.mark.parametrize(
    ("method", "url"), [("GET", "/api/system"), ("GET", "/api/log"), ("POST", "/api/restart")]
)
async def test_the_host_pages_need_a_session(site, method, url):
    async with site as s:
        status, _ = await send(s, method, url, {})
        assert status == 401


async def test_the_state_of_the_host_and_the_service_are_shown(site):
    async with site as s:
        await s.sign_in()
        status, body = await send(s, "GET", "/api/system")
        assert status == 200
        assert body["service"]["version"] and body["service"]["canRestart"] is False
        assert body["disks"] and "network" in body


async def test_the_log_is_shown_most_recent_last_and_limited(site):
    memory = report.LogMemory()
    logger = logging.getLogger("deckha.test.system")
    logger.addHandler(memory)
    logger.setLevel(logging.INFO)
    try:
        for number in range(5):
            logger.info("line %d", number)
        async with site as s:
            s.web.memory = memory
            await s.sign_in()
            status, body = await send(s, "GET", "/api/log?lines=2")
            assert status == 200
            assert [line.rsplit(": ", 1)[1] for line in body["lines"]] == ["line 3", "line 4"]
            assert body["kept"] == 5
            assert (await send(s, "GET", "/api/log?lines=x"))[0] == 400
    finally:
        logger.removeHandler(memory)


async def test_the_log_is_empty_when_it_is_not_kept(site):
    async with site as s:
        await s.sign_in()
        assert (await send(s, "GET", "/api/log"))[1] == {"lines": [], "kept": 0}


async def test_a_restart_is_refused_outside_the_service(site, monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    async with site as s:
        await s.sign_in()
        s.web.on_restart = lambda: pytest.fail("must not stop")
        status, body = await send(s, "POST", "/api/restart")
        assert status == 409 and "by hand" in body["error"]


async def test_a_restart_stops_the_daemon_after_answering(site, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "x")
    stopped = []
    async with site as s:
        await s.sign_in()
        s.web.on_restart = lambda: stopped.append(True)
        status, body = await send(s, "POST", "/api/restart")
        assert status == 202 and body == {"restarting": True}
        assert (await send(s, "GET", "/api/system"))[1]["service"]["canRestart"] is True
        await wait_until(lambda: stopped)


def test_a_folder_on_a_disk_already_listed_is_not_listed_again(tmp_path):
    (tmp_path / "inner").mkdir()
    found = system.disks([str(tmp_path), str(tmp_path / "inner"), str(tmp_path / "missing")])
    assert [disk["path"] for disk in found] == [str(tmp_path)]
