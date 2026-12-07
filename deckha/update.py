"""Which release is the latest: asked of GitHub only when the editor asks, never in the background.

Only the version number and the release page are used. Nothing about the installation is sent;
GitHub sees the address of this host, as for any page it serves.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass

import aiohttp

RELEASES = "https://api.github.com/repos/adrianoamalfi/deckha/releases?per_page=10"
PAGE = "https://github.com/adrianoamalfi/deckha/releases"
_TAG = re.compile(r"^v(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")
_KEEP = 6 * 3600  # seconds an answer is reused
_PAUSE = 30  # seconds before another question is sent to GitHub
_NOTES = 1500  # characters of the release notes shown


@dataclass(frozen=True)
class Release:
    version: str
    tag: str
    prerelease: bool
    url: str
    notes: str


def parse(version: str) -> tuple[int, int, int] | None:
    found = _TAG.match(version if version.startswith("v") else f"v{version}")
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def latest(releases: object) -> Release | None:
    """The newest published release of a GitHub answer; ones that do not look right are skipped."""
    best: tuple[tuple[int, int, int], Release] | None = None
    for item in releases if isinstance(releases, list) else []:
        if not isinstance(item, dict) or item.get("draft") is not False:
            continue
        tag, url, notes = item.get("tag_name"), item.get("html_url"), item.get("body")
        if not isinstance(tag, str) or not isinstance(url, str) or not url.startswith(PAGE):
            continue
        number = parse(tag)
        if number is None:
            continue
        release = Release(
            version=tag[1:],
            tag=tag,
            prerelease=item.get("prerelease") is True,
            url=url,
            notes=notes[:_NOTES] if isinstance(notes, str) else "",
        )
        if best is None or number > best[0]:
            best = (number, release)
    return best[1] if best else None


class Updates:
    """The answer about the latest release, kept for a while so GitHub is not asked again."""

    def __init__(self, current: str, url: str = RELEASES) -> None:
        self.current = current
        self.url = url
        self._answer: dict | None = None
        self._at: float = -_KEEP
        self._asked: float = -_KEEP

    def _state(self, release: Release | None, problem: str = "") -> dict:
        have, found = parse(self.current), parse(release.tag) if release else None
        return {
            "current": self.current,
            "latest": asdict(release) if release else None,
            "newer": bool(have and found and found > have),
            "problem": problem,
        }

    async def check(self, force: bool = False) -> dict:
        now = time.monotonic()
        if self._answer and now - self._at < (_PAUSE if force else _KEEP):
            return self._answer
        if now - self._asked < _PAUSE:  # also after a failure: GitHub limits the questions
            return self._answer or self._state(None, "Asked a moment ago. Try again shortly.")
        self._asked = now
        try:
            async with (
                aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session,
                session.get(self.url, headers={"Accept": "application/vnd.github+json"}) as reply,
            ):
                if reply.status != 200:
                    return self._state(None, f"GitHub answered {reply.status}")
                release = latest(await reply.json(content_type=None))
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return self._state(None, "GitHub cannot be reached from this host")
        if release is None:
            return self._state(None, "No release found")
        self._answer, self._at = self._state(release), now
        return self._answer
