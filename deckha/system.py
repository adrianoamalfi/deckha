"""How the host is doing: memory, disk, load, network. Read only, from /proc and /sys.

Nothing here needs a privilege: the service runs confined, and these files are open to it.
What cannot be read is left out, never an error.
"""

from __future__ import annotations

import fcntl
import os
import platform
import re
import shutil
import socket
import struct
from pathlib import Path

_SIOCGIFADDR, _SIOCGIFNETMASK = 0x8915, 0x891B


def _read(path: Path) -> str:
    try:
        return path.read_text("utf-8", "replace").strip("\0\n ")
    except OSError:
        return ""


def _meminfo(root: Path) -> dict[str, int]:
    found = {}
    for line in _read(root / "proc/meminfo").splitlines():
        name, _, rest = line.partition(":")
        digits = rest.split()
        if digits and digits[0].isdigit():
            found[name] = int(digits[0]) * 1024
    return found


def memory(root: Path) -> dict | None:
    info = _meminfo(root)
    if "MemTotal" not in info:
        return None
    return {
        "total": info["MemTotal"],
        "available": info.get("MemAvailable", info.get("MemFree", 0)),
        "swapTotal": info.get("SwapTotal", 0),
        "swapFree": info.get("SwapFree", 0),
    }


def uptime(root: Path) -> int | None:
    first = _read(root / "proc/uptime").split()
    try:
        return int(float(first[0]))
    except (IndexError, ValueError):
        return None


def load(root: Path) -> list[float] | None:
    parts = _read(root / "proc/loadavg").split()
    try:
        return [float(part) for part in parts[:3]] if len(parts) >= 3 else None
    except ValueError:
        return None


def cpus() -> int | None:
    return os.cpu_count()


def temperature(root: Path) -> float | None:
    try:
        return int(_read(root / "sys/class/thermal/thermal_zone0/temp")) / 1000
    except ValueError:
        return None


def under_voltage(root: Path) -> bool | None:
    for sensor in sorted((root / "sys/class/hwmon").glob("hwmon*")):
        if _read(sensor / "name") == "rpi_volt":
            return {"0": False, "1": True}.get(_read(sensor / "in0_lcrit_alarm"))
    return None


def disks(paths: list[str]) -> list[dict]:
    found, seen = [], set()
    for path in paths:
        try:
            usage, device = shutil.disk_usage(path), os.stat(path).st_dev
        except OSError:
            continue
        if device in seen:  # a folder on a disk that is already listed
            continue
        seen.add(device)
        found.append({"path": path, "total": usage.total, "free": usage.free})
    return found


def _ioctl(name: str, request: int) -> str | None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            answer = fcntl.ioctl(probe.fileno(), request, struct.pack("256s", name.encode()[:15]))
        except OSError:
            return None
    return socket.inet_ntoa(answer[20:24])


def addresses(root: Path) -> list[dict]:
    """The IPv4 address and subnet of every interface that has one, except the loopback."""
    found = []
    for link in sorted((root / "sys/class/net").glob("*")):
        if link.name == "lo":
            continue
        address, mask = _ioctl(link.name, _SIOCGIFADDR), _ioctl(link.name, _SIOCGIFNETMASK)
        if address:
            prefix = bin(int.from_bytes(socket.inet_aton(mask), "big")).count("1") if mask else None
            found.append(
                {
                    "name": link.name,
                    "address": address,
                    "prefix": prefix,
                    "mac": _read(link / "address"),
                    "up": _read(link / "operstate") in ("up", "unknown"),
                }
            )
    return found


def gateway(root: Path) -> str | None:
    for line in _read(root / "proc/net/route").splitlines()[1:]:
        fields = line.split()
        if len(fields) > 2 and fields[1] == "00000000" and int(fields[3], 16) & 2:
            return socket.inet_ntoa(struct.pack("<I", int(fields[2], 16)))
    return None


def dns(root: Path) -> list[str]:
    # With systemd-resolved the stub at 127.0.0.53 hides the servers that are really asked.
    for name in ("run/systemd/resolve/resolv.conf", "etc/resolv.conf"):
        found = re.findall(r"^nameserver\s+(\S+)", _read(root / name), re.MULTILINE)
        if found and found != ["127.0.0.53"]:
            return found
    return []


def model(root: Path) -> str:
    return _read(root / "proc/device-tree/model") or platform.machine()


def operating_system(root: Path) -> str:
    found = re.search(r'^PRETTY_NAME="?([^"\n]+)', _read(root / "etc/os-release"), re.MULTILINE)
    return found[1] if found else platform.platform()


def status(root: Path | str = "/", folders: list[str] | None = None) -> dict:
    root = Path(root)
    return {
        "hostname": platform.node(),
        "model": model(root),
        "os": operating_system(root),
        "kernel": f"{platform.release()} {platform.machine()}",
        "python": platform.python_version(),
        "uptime": uptime(root),
        "load": load(root),
        "cpus": cpus(),
        "temperature": temperature(root),
        "underVoltage": under_voltage(root),
        "memory": memory(root),
        "disks": disks(folders or ["/", "/etc/deckha"]),
        "network": {
            "interfaces": addresses(root),
            "gateway": gateway(root),
            "dns": dns(root),
        },
    }
