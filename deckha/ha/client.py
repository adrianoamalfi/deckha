"""Home Assistant client: services over REST, state changes over WebSocket.

The connection is kept alive in the background. After every (re)connection the
whole state cache is read again, so changes made while away are not lost.
The access token must never reach a log line or an error message.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Callable
from typing import Any

import aiohttp
import websockets
import websockets.asyncio.client

logger = logging.getLogger(__name__)

# websockets logs every frame at DEBUG, including the authentication one.
_wire_logger = logging.getLogger("deckha.ha.wire")
_wire_logger.setLevel(logging.WARNING)

_MAX_MESSAGE = 16 * 1024 * 1024
_PING_SECONDS = 10
_MAX_PICTURE = 3 * 1024 * 1024
_STARTING_STATES = ("STARTING", "NOT_RUNNING")
_NETWORK_ERRORS = (
    OSError,
    TimeoutError,
    ValueError,
    aiohttp.ClientError,
    websockets.WebSocketException,
)


_REASON_LENGTH = 200


class HAError(RuntimeError):
    pass


class HARefusedError(HAError):
    """Home Assistant understood the request and would not carry it out."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


class HAAuthError(HAError):
    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message
            or "Home Assistant rejected the access token. Create a new long-lived token "
            "(profile, Security) and set home_assistant.token in the config file."
        )


class HAUnavailableError(HAError):
    pass


class HAClient:
    def __init__(
        self,
        url: str,
        token: str,
        retry_initial: float = 1.0,
        retry_max: float = 10.0,
        timeout: float = 5.0,
        startup_poll: float = 3.0,
    ) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.online = False
        self.starting = False  # connected, but not every entity exists yet
        self.commands: bool | None = None  # whether this user may listen for the asked event
        self._wanted: tuple[str, Callable[[object], Any]] | None = None  # an event and its taker
        self._startup_poll = startup_poll
        self._retry_initial = retry_initial
        self._retry_max = retry_max
        self._timeout = timeout
        self._states: dict[str, dict] = {}
        self._state_listeners: list[tuple[str | None, Callable]] = []
        self._connection_listeners: list[Callable[[bool], Any]] = []
        self._auth_listeners: list[Callable[[HAAuthError], Any]] = []
        self._session: aiohttp.ClientSession | None = None
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        """Connect in the background.

        Returns after the first attempt, successful or not. Only a rejected token
        is an error: an unreachable Home Assistant is retried until it appears.
        """
        self._session = _session(self.token, self._timeout)
        first_attempt: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._task = asyncio.create_task(self._run(first_attempt))
        try:
            await first_attempt
        except HAAuthError:
            await self.stop()
            raise

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        self.online = False
        if self._session:
            await self._session.close()
            self._session = None

    # --- services and states ---

    async def call_service(
        self, domain: str, service: str, entity_id: str, data: dict[str, Any] | None = None
    ) -> None:
        if not self.online or not self._session:
            raise HAUnavailableError("Home Assistant is not connected.")
        body = {"entity_id": entity_id, **(data or {})}
        url = f"{self.url}/api/services/{domain}/{service}"
        async with self._session.post(url, json=body, allow_redirects=False) as response:
            if response.status == 401:
                raise HAAuthError
            if not 200 <= response.status < 300:
                text = f"{domain}.{service} failed with HTTP {response.status}"
                # A refusal may echo part of a code or a transformed version of it.
                if "code" not in body and (reason := await self._reason(response)):
                    text += f": {reason}"
                raise HARefusedError(text, response.status)

    async def _reason(self, response: aiohttp.ClientResponse) -> str:
        """What Home Assistant says about a refusal, fit for one line of the log."""
        try:
            message = (await response.json())["message"]
        except (aiohttp.ClientError, ValueError, KeyError, TypeError):
            return ""
        if not isinstance(message, str):
            return ""
        if self.token:
            message = message.replace(self.token, "***")
        return " ".join(message.split())[:_REASON_LENGTH]

    async def fire_event(self, kind: str, data: dict[str, Any]) -> None:
        """Send an event to Home Assistant, which lets only administrators do it."""
        if not self.online or not self._session:
            raise HAUnavailableError("Home Assistant is not connected.")
        async with self._session.post(f"{self.url}/api/events/{kind}", json=data) as response:
            # 401 here is a user without the right, not a bad token: the connection is up.
            if response.status in (401, 403):
                raise HAError("the token's user is not an administrator")
            if response.status >= 400:
                raise HAError(f"HTTP {response.status}")

    async def fetch_picture(self, path: str) -> bytes:
        """A picture served by Home Assistant itself, such as the cover of a track.

        Only a path on Home Assistant is asked for, and redirects are not followed: the
        token goes nowhere else. The path may carry its own secrets: never log it.
        """
        if not self._session or not path.startswith("/") or path.startswith("//"):
            raise HAError("not a picture of Home Assistant")
        async with self._session.get(f"{self.url}{path}", allow_redirects=False) as response:
            if response.status != 200:
                raise HAError(f"HTTP {response.status}")
            data = bytearray()
            async for piece in response.content.iter_chunked(65536):
                data += piece
                if len(data) > _MAX_PICTURE:
                    raise HAError("picture too large")
            return bytes(data)

    def get_state(self, entity_id: str) -> dict | None:
        return self._states.get(entity_id)

    def states(self) -> list[dict]:
        return list(self._states.values())

    # --- listeners ---

    def on_state_changed(self, callback: Callable, entity_id: str | None = None) -> None:
        """Call back with (entity_id, state); state is None when the entity is removed."""
        self._state_listeners.append((entity_id, callback))

    def on_event(self, kind: str, callback: Callable[[object], Any]) -> None:
        """Call back with the data of every event of one more kind. One kind only."""
        self._wanted = kind, callback

    def on_connection(self, callback: Callable[[bool], Any]) -> None:
        self._connection_listeners.append(callback)

    def on_auth_failure(self, callback: Callable[[HAAuthError], Any]) -> None:
        self._auth_listeners.append(callback)

    # --- connection ---

    async def _run(self, first_attempt: asyncio.Future) -> None:
        delay = self._retry_initial
        reported = False
        while True:
            try:
                await self._connect_and_listen(first_attempt)
                problem = "connection closed"
            except HAAuthError as error:
                # Retrying a bad token can get this host banned by Home Assistant.
                self._set_online(False)
                if first_attempt.done():
                    logger.error("%s", error)
                    await self._notify(self._auth_listeners, error)
                else:
                    first_attempt.set_exception(error)
                return
            except _NETWORK_ERRORS as error:
                problem = type(error).__name__
            except Exception:
                logger.exception("Unexpected Home Assistant client error")
                problem = "unexpected error"
            if self.online:
                delay = self._retry_initial
                reported = False
                self._set_online(False)
            if not first_attempt.done():
                first_attempt.set_result(None)
            log = logger.debug if reported else logger.warning
            log("Home Assistant not reachable at %s (%s), retrying", self.url, problem)
            reported = True
            await asyncio.sleep(delay)
            delay = min(delay * 2, self._retry_max)

    async def _connect_and_listen(self, first_attempt: asyncio.Future) -> None:
        ws_url = self.url.replace("http", "ws", 1) + "/api/websocket"
        async with websockets.asyncio.client.connect(
            ws_url,
            logger=_wire_logger,
            open_timeout=self._timeout,
            close_timeout=1,
            ping_interval=_PING_SECONDS,
            ping_timeout=_PING_SECONDS,
            max_size=_MAX_MESSAGE,
        ) as ws:
            async with asyncio.timeout(self._timeout):
                await self._authenticate(ws)
                await self._subscribe(ws)
            states = await _read_states(self._session, self.url)
            self._states = {state["entity_id"]: state for state in states}
            self.starting = await _is_starting(self._session, self.url)
            logger.info(
                "Home Assistant connected, %d entities%s",
                len(self._states),
                ", still starting" if self.starting else "",
            )
            self._set_online(True)
            if not first_attempt.done():
                first_attempt.set_result(None)
            waiting = asyncio.create_task(self._await_start()) if self.starting else None
            try:
                async for message in ws:
                    await self._handle(json.loads(message))
            finally:
                if waiting:
                    waiting.cancel()
                    await asyncio.gather(waiting, return_exceptions=True)

    async def _await_start(self) -> None:
        """Wait for Home Assistant to finish starting, then look for entities again."""
        while True:
            await asyncio.sleep(self._startup_poll)
            try:
                if await _is_starting(self._session, self.url):
                    continue
                states = await _read_states(self._session, self.url)
            except (HAError, *_NETWORK_ERRORS) as error:
                logger.debug("Home Assistant not ready (%s)", type(error).__name__)
                continue
            except Exception:
                logger.exception("Unexpected reply while Home Assistant starts")
                continue
            # What events have delivered meanwhile is newer than this reading.
            for state in states:
                self._states.setdefault(state["entity_id"], state)
            self.starting = False
            logger.info("Home Assistant finished starting, %d entities", len(self._states))
            await self._notify(self._connection_listeners, True)
            return

    async def _authenticate(self, ws) -> None:
        if json.loads(await ws.recv()).get("type") != "auth_required":
            raise ValueError("not a Home Assistant WebSocket")
        await ws.send(json.dumps({"type": "auth", "access_token": self.token}))
        reply = json.loads(await ws.recv()).get("type")
        if reply == "auth_invalid":
            raise HAAuthError
        if reply != "auth_ok":
            raise ValueError("unexpected authentication reply")

    async def _subscribe(self, ws) -> None:
        await ws.send(
            json.dumps({"id": 1, "type": "subscribe_events", "event_type": "state_changed"})
        )
        reply = json.loads(await ws.recv())
        if reply.get("type") != "result" or not reply.get("success"):
            raise ValueError("subscription refused")
        if self._wanted:
            await self._subscribe_wanted(ws)

    async def _subscribe_wanted(self, ws) -> None:
        kind = self._wanted[0]
        await ws.send(json.dumps({"id": 2, "type": "subscribe_events", "event_type": kind}))
        while True:  # changes of state may come first: all states are read after this anyway
            reply = json.loads(await ws.recv())
            if reply.get("type") == "result" and reply.get("id") == 2:
                break
        self.commands = bool(reply.get("success"))
        if not self.commands:
            logger.warning(
                "Home Assistant cannot send %s to the deck: the token's user is not an "
                "administrator",
                kind,
            )

    async def _handle(self, message: dict) -> None:
        if message.get("type") != "event":
            return
        event = message.get("event", {})
        kind = event.get("event_type")
        if self._wanted and kind == self._wanted[0]:
            await self._notify([self._wanted[1]], event.get("data"))
            return
        if kind != "state_changed":
            return
        data = event.get("data", {})
        entity_id = data.get("entity_id", "")
        state = data.get("new_state")
        if state:
            self._states[entity_id] = state
        else:
            self._states.pop(entity_id, None)
        listeners = [cb for wanted, cb in self._state_listeners if wanted in (None, entity_id)]
        await self._notify(listeners, entity_id, state)

    def _set_online(self, online: bool) -> None:
        if online == self.online:
            return
        self.online = online
        for callback in self._connection_listeners:
            try:
                callback(online)
            except Exception:
                logger.exception("Connection listener error")

    @staticmethod
    async def _notify(callbacks: list[Callable], *args: Any) -> None:
        for callback in callbacks:
            try:
                result = callback(*args)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.exception("Home Assistant listener error")


async def fetch_states(url: str, token: str, limit: float = 5.0) -> list[dict]:
    """One-off read of all states."""
    async with _session(token, limit) as session:
        try:
            return await _read_states(session, url.rstrip("/"))
        except _NETWORK_ERRORS as error:
            raise HAUnavailableError(
                f"Home Assistant not reachable at {url} ({type(error).__name__})."
            ) from None


def _session(token: str, timeout: float) -> aiohttp.ClientSession:
    return aiohttp.ClientSession(
        headers={"Authorization": f"Bearer {token}"},
        timeout=aiohttp.ClientTimeout(total=timeout),
    )


async def _is_starting(session: aiohttp.ClientSession, url: str) -> bool:
    """Only the state is taken from the configuration, which also holds the home's location."""
    async with session.get(f"{url}/api/config") as response:
        if response.status == 401:
            raise HAAuthError
        if response.status != 200:
            return False
        return (await response.json()).get("state") in _STARTING_STATES


async def _read_states(session: aiohttp.ClientSession, url: str) -> list[dict]:
    async with session.get(f"{url}/api/states") as response:
        if response.status == 401:
            raise HAAuthError
        response.raise_for_status()
        return await response.json()
