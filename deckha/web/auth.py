"""Pairing a browser: a short-lived code shown on the deck, exchanged for a session."""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import time
from collections.abc import Callable

CODE_SECONDS = 120
SESSION_SECONDS = 30 * 24 * 3600
_TRIES = 5
_FIRST_WAIT = 60
_LONGEST_WAIT = 900


class WrongCode(ValueError):
    pass


class TooSoon(RuntimeError):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"Too many wrong codes: wait {seconds} seconds")
        self.seconds = seconds


class Pairing:
    """Codes and sessions live in memory: a restart of the daemon signs everybody out."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._code: str | None = None
        self._code_ends = 0.0
        self._failures = 0  # wrong tries since the last success, across codes
        self._locked_until = 0.0
        self._sessions: dict[str, float] = {}  # digest -> end

    def request(self) -> tuple[str, int]:
        """The code to show and for how many seconds it is still good."""
        now = self._clock()
        if now < self._locked_until:
            raise TooSoon(math.ceil(self._locked_until - now))
        if self._code is None or now >= self._code_ends:
            self._code = f"{secrets.randbelow(1_000_000):06d}"
            self._code_ends = now + CODE_SECONDS
        return self._code, math.ceil(self._code_ends - now)

    def redeem(self, code: object) -> str:
        now = self._clock()
        if self._code is None or now >= self._code_ends:
            raise WrongCode("That code is no longer valid: ask for a new one")
        if not (
            isinstance(code, str)
            and code.isascii()
            and hmac.compare_digest(code.encode(), self._code.encode())
        ):
            self._failures += 1
            if self._failures % _TRIES == 0:
                self._code = None
                rounds = self._failures // _TRIES - 1
                self._locked_until = now + min(_FIRST_WAIT * 2 ** min(rounds, 8), _LONGEST_WAIT)
            raise WrongCode("Wrong code")
        self._code = None
        self._failures = 0
        session = secrets.token_urlsafe(32)
        self._sessions = {key: end for key, end in self._sessions.items() if end > now}
        self._sessions[_digest(session)] = now + SESSION_SECONDS
        return session

    def valid(self, session: str | None) -> bool:
        return bool(session) and self._sessions.get(_digest(session), 0) > self._clock()

    def forget(self, session: str | None) -> None:
        if session:
            self._sessions.pop(_digest(session), None)


def _digest(session: str) -> str:
    return hashlib.sha256(session.encode()).hexdigest()
