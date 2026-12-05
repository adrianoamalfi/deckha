"""Shared fixtures: an in-process fake Home Assistant (REST + WebSocket)."""

from __future__ import annotations

import asyncio
import copy

import pytest
from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestServer, unused_port

TOKEN = "test-token-5e1f0c9a7b3d4e2f8a6c1b0d9e8f7a6b5c4d3e2f1a0b9c8d"

STATES = {
    "light.desk": {"entity_id": "light.desk", "state": "off", "attributes": {}},
    "scene.movie": {"entity_id": "scene.movie", "state": "2026-01-01", "attributes": {}},
    "lock.door": {"entity_id": "lock.door", "state": "locked", "attributes": {}},
    "cover.garage": {
        "entity_id": "cover.garage",
        "state": "closed",
        "attributes": {"device_class": "garage"},
    },
}


class FakeHA:
    def __init__(self) -> None:
        self.states = copy.deepcopy(STATES)
        self.calls: list[tuple[str, str, dict]] = []
        self.sockets: list[web.WebSocketResponse] = []
        self.ws_connections = 0
        self.picture: bytes | None = None
        self.picture_requests: list[str] = []
        self.subscribed = asyncio.Event()
        self.fail_services = False
        self.refusal: tuple[int, str] | None = None  # (status, message) of a refused service
        self.apply_services = True
        self.hold_services: asyncio.Event | None = None
        self.run_state: str | None = "RUNNING"  # None: /api/config answers 404
        self.admin = True  # a user who is not may not listen for or send other events
        self.command_sockets: list[tuple[web.WebSocketResponse, int]] = []
        self.events: list[tuple[str, dict]] = []  # sent to Home Assistant
        self.port = unused_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self._server: TestServer | None = None

    async def start(self) -> None:
        self._server = TestServer(self.app(), port=self.port)
        await self._server.start_server()

    async def stop(self) -> None:
        await self.drop_connections()
        if self._server:
            await self._server.close()
            self._server = None

    async def drop_connections(self) -> None:
        sockets, self.sockets = self.sockets, []
        self.command_sockets = []
        self.subscribed.clear()
        for ws in sockets:
            await ws.close()

    async def change(self, entity_id: str, state: str, notify: bool = True) -> None:
        self.states[entity_id]["state"] = state
        if notify:
            await self.push(self.states[entity_id])

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/api/states", self._states)
        app.router.add_get("/api/media_player_proxy/{entity}", self._picture)
        app.router.add_get("/api/config", self._config)
        app.router.add_post("/api/services/{domain}/{service}", self._service)
        app.router.add_get("/api/websocket", self._websocket)
        app.router.add_post("/api/events/{kind}", self._event)
        return app

    async def _states(self, request: web.Request) -> web.Response:
        self._check_auth(request)
        return web.json_response(list(self.states.values()))

    async def _picture(self, request: web.Request) -> web.Response:
        self._check_auth(request)
        self.picture_requests.append(request.path)
        if self.picture is None:
            return web.Response(status=404)
        return web.Response(body=self.picture, content_type="image/png")

    async def _config(self, request: web.Request) -> web.Response:
        self._check_auth(request)
        if self.run_state is None:
            return web.Response(status=404)
        if " " in self.run_state:
            return web.json_response([self.run_state])  # not what Home Assistant sends
        return web.json_response({"state": self.run_state, "location_name": "Home"})

    async def _service(self, request: web.Request) -> web.Response:
        self._check_auth(request)
        domain = request.match_info["domain"]
        service = request.match_info["service"]
        body = await request.json()
        self.calls.append((domain, service, body))
        if self.hold_services:
            await self.hold_services.wait()
        if self.refusal:
            status, message = self.refusal
            return web.json_response({"message": message}, status=status)
        if self.fail_services:
            return web.Response(status=500)
        state = self.states.get(body["entity_id"])
        if state and self.apply_services:
            await self._apply(state, service, body)
        return web.json_response([])

    async def _apply(self, state: dict, service: str, body: dict) -> None:
        attributes = state["attributes"]
        if service == "toggle" and state["entity_id"].startswith("climate."):
            state["state"] = "heat" if state["state"] == "off" else "off"
        elif service == "toggle":
            state["state"] = "off" if state["state"] == "on" else "on"
        elif service == "turn_on":
            state["state"] = "on"
            if "brightness_pct" in body:
                attributes["brightness"] = round(body["brightness_pct"] * 255 / 100)
            if "hs_color" in body:
                attributes.update(
                    hs_color=body["hs_color"], color_mode="hs", color_temp_kelvin=None
                )
            if "color_temp_kelvin" in body:
                kelvin = body["color_temp_kelvin"]
                attributes.update(color_temp_kelvin=kelvin, color_mode="color_temp")
            if "effect" in body:
                attributes["effect"] = body["effect"]
        elif service == "set_percentage":
            attributes["percentage"] = body["percentage"]
        elif service == "set_preset_mode":
            attributes["preset_mode"] = body["preset_mode"]
        elif service == "turn_off":
            state["state"] = "off"
            attributes.pop("brightness", None)
        elif service == "volume_set":
            attributes["volume_level"] = body["volume_level"]
        elif service == "set_temperature":
            attributes["temperature"] = body["temperature"]
        elif service == "set_hvac_mode":
            state["state"] = body["hvac_mode"]
        elif service == "set_fan_mode":
            attributes["fan_mode"] = body["fan_mode"]
        elif service == "select_source":
            attributes["source"] = body["source"]
        else:
            return
        await self.push(state)

    async def push(self, state: dict) -> None:
        for ws in self.sockets:
            if not ws.closed:
                await ws.send_json(
                    {
                        "type": "event",
                        "event": {
                            "event_type": "state_changed",
                            "data": {"entity_id": state["entity_id"], "new_state": state},
                        },
                    }
                )

    async def command(self, data: object) -> None:
        """What an automation does with `event: deckha_command`."""
        for ws, number in self.command_sockets:
            if not ws.closed:
                event = {"event_type": "deckha_command", "data": data}
                await ws.send_json({"id": number, "type": "event", "event": event})

    async def _event(self, request: web.Request) -> web.Response:
        self._check_auth(request)
        if not self.admin:
            raise web.HTTPUnauthorized()
        self.events.append((request.match_info["kind"], await request.json()))
        return web.json_response({"message": "Event fired."})

    async def _websocket(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.ws_connections += 1
        await ws.send_json({"type": "auth_required"})
        auth = await ws.receive_json()
        if auth.get("access_token") != TOKEN:
            await ws.send_json({"type": "auth_invalid"})
            await ws.close()
            return ws
        await ws.send_json({"type": "auth_ok"})
        async for msg in ws:
            if msg.type == WSMsgType.TEXT and msg.json().get("type") == "subscribe_events":
                asked = msg.json()
                states = asked["event_type"] == "state_changed"
                allowed = states or self.admin
                await ws.send_json({"id": asked["id"], "type": "result", "success": allowed})
                if states:
                    self.sockets.append(ws)
                    self.subscribed.set()
                elif allowed:
                    self.command_sockets.append((ws, asked["id"]))
        return ws

    @staticmethod
    def _check_auth(request: web.Request) -> None:
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            raise web.HTTPUnauthorized()


@pytest.fixture
async def offline_ha():
    """A fake Home Assistant that is not listening yet."""
    ha = FakeHA()
    yield ha
    await ha.stop()


@pytest.fixture
async def fake_ha(offline_ha):
    await offline_ha.start()
    return offline_ha


async def wait_until(predicate, seconds: float = 2) -> None:
    async with asyncio.timeout(seconds):
        while not predicate():  # noqa: ASYNC110 - polling a plain predicate in tests
            await asyncio.sleep(0.01)
