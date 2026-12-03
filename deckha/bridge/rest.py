"""When the deck rests, and which page its automatic rules ask for. No clocks of their own."""

from __future__ import annotations

from dataclasses import dataclass

QUIET_GRACE = 60.0  # seconds a touch keeps the deck awake during a quiet time


@dataclass(frozen=True)
class RestSettings:
    after: float | None = None  # seconds without a touch before dimming
    dim: int = 20  # brightness while dimmed
    off_after: float | None = None  # further seconds before the screen goes off
    hours: tuple[int, int] | None = None  # a quiet time: from and to, in minutes of the day
    entity: str | None = None  # quiet also while this entity is in this state
    state: str = "on"


@dataclass(frozen=True)
class AutoPage:
    entity: str
    state: str
    page: str


def in_hours(hours: tuple[int, int], minute: int) -> bool:
    start, end = hours
    return start <= minute < end if start < end else minute >= start or minute < end


class Rest:
    """Between awake and off: from the last touch, and from the quiet times."""

    def __init__(self, settings: RestSettings, now: float, grace: float = QUIET_GRACE) -> None:
        self.settings = settings
        self.grace = grace
        self.touched = now
        self.quiet_since: float | None = None

    def touch(self, now: float) -> None:
        self.touched = now

    def set_quiet(self, quiet: bool, now: float) -> None:
        if quiet and self.quiet_since is None:
            self.quiet_since = now
        elif not quiet and self.quiet_since is not None:
            self.quiet_since = None
            self.touched = now  # the quiet time is over: wake up

    def stage(self, now: float) -> str:
        """ "awake", "dim" or "off"."""
        dims = self._dims_at()
        if dims is None or now < dims:
            return "awake"
        off = self.settings.off_after
        return "off" if off is not None and now >= dims + off else "dim"

    def seconds_to_change(self, now: float) -> float | None:
        dims = self._dims_at()
        if dims is None:
            return None
        if now < dims:
            return dims - now
        off = self.settings.off_after
        if off is None or now >= dims + off:
            return None
        return dims + off - now

    def _dims_at(self) -> float | None:
        after = self.settings.after
        usual = None if after is None else self.touched + after
        if self.quiet_since is None:
            return usual
        wait = self.grace if after is None else min(after, self.grace)
        quiet = max(self.touched + wait, self.quiet_since)
        # A quiet time only ever brings rest forward.
        return quiet if usual is None else min(usual, quiet)


class PageFollower:
    """The page the rules ask for, and where to go back to once they no longer do."""

    def __init__(self) -> None:
        self.wanted: str | None = None
        self.pending = False  # what is wanted changed and has not been acted on
        self.shown: str | None = None  # the page put up by a rule, while it is still up
        self._back: tuple[str, list[str]] | None = None

    def ask(self, page: str | None) -> None:
        if page != self.wanted:
            self.wanted = page
            self.pending = True

    def navigated(self) -> None:
        """Someone chose a page: the deck is theirs again."""
        self.shown = self._back = None

    def due(self, current: str, trail: list[str]) -> tuple[str, list[str]] | None:
        """The page to move to now, with the way back from it; None to stay."""
        if not self.pending:
            return None
        self.pending = False
        if self.wanted is not None:
            if self.wanted == current:
                if self.shown != current:  # already there: it stays, with nowhere to go back to
                    self.shown, self._back = current, None
                return None
            if self.shown != current:
                self._back = current, list(trail)
            self.shown = self.wanted
            return self.wanted, []
        back, shown = self._back, self.shown
        self.navigated()
        return back if shown == current else None
