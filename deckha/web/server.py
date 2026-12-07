"""HTTP interface of the web editor.

Everything about the home and every change needs a session, obtained with a code shown on
the deck. The Home Assistant token and the file's text are never part of a reply.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import math
import os
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from deckha import __version__, report, system, update
from deckha.bridge import actions, activity, knobs, params
from deckha.bridge.codes import AlarmCodes, CodeStoreError
from deckha.bridge.config import (
    HOME,
    TOKEN_PLACEHOLDER,
    BridgeConfig,
    KeyBinding,
    WindowValue,
)
from deckha.bridge.core import DeckBridge
from deckha.bridge.window import (
    CLOCK,
    PLAYING,
    VALUES,
    VIEWS,
    WEATHER,
    NowPlaying,
    NowWeather,
    Readings,
)
from deckha.ha.client import HAAuthError, HAUnavailableError, fetch_states
from deckha.hid.layout import BUTTONS, DIALS, LCD_KEYS
from deckha.renderer import icons
from deckha.web import backup
from deckha.web.auth import SESSION_SECONDS, Pairing, TooSoon, WrongCode
from deckha.web.store import (
    BehaviourForm,
    Clip,
    ConfigStore,
    DialForm,
    KeyForm,
    PageForm,
    StaleConfig,
    ValuesForm,
    WindowForm,
    behaviour,
)

logger = logging.getLogger(__name__)

_COOKIE = "deckha_session"
_STATIC = Path(__file__).resolve().parent / "static"
_FILES = {
    "/": (_STATIC / "index.html", "text/html"),
    "/app.css": (_STATIC / "app.css", "text/css"),
    "/app.js": (_STATIC / "app.js", "text/javascript"),
    "/inter.ttf": (icons.ASSETS / "Inter.ttf", "font/ttf"),
    "/mdi.ttf": (icons.FONT_FILE, "font/ttf"),
}
_UI_TYPES = {
    ".css": "text/css",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".json": "application/json",
}
_OPEN = ("/api/session", "/api/pair/request", "/api/pair", "/api/signout")
_LOCAL_NAMES = (".local", ".lan", ".home", ".home.arpa", ".internal")
_POLICY = (
    "default-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)
# Kinds of entity a key can do something with.
_DOMAINS = frozenset(actions.DEFAULT_SERVICES) | {
    "climate", "cover", "fan", "group", "humidifier", "input_boolean", "input_number", "light",
    "number", "remote", "siren", "switch", "valve",
}  # fmt: skip
# Kinds of entity that can only be read, offered for the values of the wide window.
_READ_ONLY = frozenset(
    {"binary_sensor", "device_tracker", "input_number", "input_select", "number", "person",
     "schedule", "select", "sensor", "sun", "weather"}
)  # fmt: skip
_ICON_LIMIT = 48
_CODE_NOT_WRITTEN = "The code could not be written on the Raspberry Pi"


class WebEditor:
    def __init__(
        self,
        bridge: DeckBridge,
        config_path: Path | str,
        host: str = "0.0.0.0",
        port: int = 8080,
        pairing: Pairing | None = None,
        connection_pause: float = 5.0,
        memory: report.LogMemory | None = None,
    ) -> None:
        self.bridge = bridge
        self.store = ConfigStore(config_path)
        self.pairing = pairing or Pairing()
        self.host = host
        self.port = port
        self._saving = asyncio.Lock()
        self._saving_code = asyncio.Lock()
        self._clip: Clip | None = None  # what was copied, until the daemon restarts
        # Home Assistant bans addresses that keep presenting bad tokens.
        self._connection_pause = connection_pause
        self._next_test = 0.0
        self.memory = memory  # the log, for the diagnostics
        self.updates = update.Updates(__version__)
        self.on_restart: Callable[[], None] | None = None  # stops the service, set by the daemon
        self._runner: web.AppRunner | None = None

    async def start(self) -> bool:
        """Serve the editor. If that fails the deck keeps working without it."""
        runner = web.AppRunner(self.app(), access_log=None, shutdown_timeout=1.0)
        await runner.setup()
        try:
            await web.TCPSite(runner, self.host, self.port).start()
        except (OSError, OverflowError) as error:
            await runner.cleanup()
            reason = getattr(error, "strerror", None) or error
            logger.error("The web editor is not available on port %d: %s", self.port, reason)
            return False
        self._runner = runner
        logger.info("Web editor on port %d", self.port)
        return True

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard], client_max_size=16 * 1024)
        for url in _FILES:
            app.router.add_get(url, self._file)
        app.router.add_get(r"/ui/{name:[A-Za-z0-9_.-]+}", self._component_file)
        app.router.add_get(r"/vendor/{name:[A-Za-z0-9_.-]+}", self._component_file)
        if os.environ.get("DECKHA_CATALOG") == "1":  # the living catalog, for development
            app.router.add_get("/catalog", self._catalog)
        app.router.add_get("/api/session", self._session)
        app.router.add_post("/api/pair/request", self._request_code)
        app.router.add_post("/api/pair", self._pair)
        app.router.add_post("/api/signout", self._sign_out)
        app.router.add_get("/api/deck", self._deck)
        app.router.add_get("/api/entities", self._entities)
        app.router.add_get("/api/icons", self._icons)
        app.router.add_get(r"/api/keys/{key:\d{1,2}}.png", self._picture)
        app.router.add_post("/api/preview", self._preview)
        app.router.add_put(r"/api/keys/{key:\d{1,2}}", self._save)
        app.router.add_delete(r"/api/keys/{key:\d{1,2}}", self._remove)
        app.router.add_put(r"/api/dials/{index:\d}", self._save_dial)
        app.router.add_delete(r"/api/dials/{index:\d}", self._remove_dial)
        app.router.add_put(r"/api/buttons/{index:\d}", self._save_button)
        app.router.add_delete(r"/api/buttons/{index:\d}", self._remove_button)
        app.router.add_post("/api/pages", self._add_page)
        app.router.add_put(r"/api/pages/{name:[a-z0-9_-]{1,30}}", self._save_page)
        app.router.add_delete(r"/api/pages/{name:[a-z0-9_-]{1,30}}", self._remove_page)
        app.router.add_get("/api/window.png", self._window_picture)
        app.router.add_put("/api/window", self._save_window)
        app.router.add_post("/api/window/preview", self._preview_window)
        app.router.add_post("/api/undo", self._undo)
        app.router.add_put(
            r"/api/alarm-codes/{entity:alarm_control_panel\.[a-z0-9_]{1,100}}", self._set_code
        )
        app.router.add_delete(
            r"/api/alarm-codes/{entity:alarm_control_panel\.[a-z0-9_]{1,100}}", self._clear_code
        )
        app.router.add_put("/api/brightness", self._brightness)
        app.router.add_put("/api/behaviour", self._behaviour)
        app.router.add_put("/api/connection", self._connection)
        app.router.add_get("/api/backup", self._backup)
        app.router.add_post("/api/restore/check", self._check_restore)
        app.router.add_post("/api/restore", self._restore)
        app.router.add_get("/api/diagnostics", self._diagnostics)
        app.router.add_get("/api/system", self._system)
        app.router.add_get("/api/log", self._log)
        app.router.add_get("/api/update", self._update)
        app.router.add_post("/api/restart", self._restart)
        app.router.add_post("/api/move", self._move)
        app.router.add_post("/api/copy", self._copy)
        app.router.add_post("/api/paste", self._paste)
        page = r"/api/pages/{name:[a-z0-9_-]{1,30}}"
        app.router.add_post(page + "/duplicate", self._duplicate_page)
        app.router.add_post(page + "/move", self._reorder_page)
        app.on_response_prepare.append(self._headers)
        return app

    @web.middleware
    async def _guard(self, request: web.Request, handler):
        # A name that is not a local one may be a foreign site pointed at this address.
        if not _is_local(request.host):
            return _problem(403, "Open the editor with the deck host's address or local name")
        if request.method != "GET":
            # Other sites cannot add this header without permission, which is never given.
            origin = request.headers.get("Origin")
            if request.headers.get("X-DeckHA") != "1" or (
                origin and urlsplit(origin).netloc != request.host
            ):
                return _problem(403, "Request refused")
        if request.path.startswith("/api/") and request.path not in _OPEN:
            if not self.pairing.valid(request.cookies.get(_COOKIE)):
                return _problem(401, "Sign in first")
        return await handler(request)

    async def _headers(self, request: web.Request, response: web.StreamResponse) -> None:
        response.headers["Content-Security-Policy"] = _POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        # Fonts are large and never secret; everything else is read afresh.
        keep = request.path.endswith(".ttf")
        response.headers["Cache-Control"] = "max-age=86400" if keep else "no-store"

    async def _file(self, request: web.Request) -> web.StreamResponse:
        path, kind = _FILES[request.path]
        return web.FileResponse(path, headers={"Content-Type": kind})

    async def _component_file(self, request: web.Request) -> web.StreamResponse:
        """The files of the design system: components, tokens and the libraries they use."""
        folder = request.path.split("/")[1]
        path = _STATIC / folder / request.match_info["name"]
        kind = _UI_TYPES.get(path.suffix)
        if kind is None or not path.is_file():
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={"Content-Type": kind})

    async def _catalog(self, request: web.Request) -> web.StreamResponse:
        return web.FileResponse(_STATIC / "ui/catalog.html", headers={"Content-Type": "text/html"})

    # --- signing in ---

    async def _session(self, request: web.Request) -> web.Response:
        return web.json_response({"signedIn": self.pairing.valid(request.cookies.get(_COOKIE))})

    async def _request_code(self, request: web.Request) -> web.Response:
        if not self.bridge.deck.connected:
            return _problem(503, "The deck is not connected")
        try:
            code, seconds = self.pairing.request()
        except TooSoon as wait:
            return web.json_response({"error": str(wait), "wait": wait.seconds}, status=429)
        try:
            self.bridge.show_code(code, seconds)
        except RuntimeError as error:
            return _problem(503, str(error))
        logger.info("Web editor: a sign-in code is on the deck")
        return web.json_response({"seconds": seconds})

    async def _pair(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            session = self.pairing.redeem(body.get("code"))
        except WrongCode as error:
            logger.warning("Web editor: sign-in refused")
            return _problem(403, str(error))
        self.bridge.hide_code()
        logger.info("Web editor: a browser signed in")
        response = web.json_response({})
        response.set_cookie(
            _COOKIE, session, max_age=SESSION_SECONDS, httponly=True, samesite="Strict"
        )
        return response

    async def _sign_out(self, request: web.Request) -> web.Response:
        self.pairing.forget(request.cookies.get(_COOKIE))
        response = web.json_response({})
        response.del_cookie(_COOKIE)
        return response

    # --- reading ---

    async def _deck(self, request: web.Request) -> web.Response:
        error = version = None
        config = self.bridge.config
        try:
            snapshot = await asyncio.to_thread(self.store.read)
            config, version = snapshot.config, snapshot.version
        except (OSError, ValueError) as problem:
            error = str(problem)
        ha = self.bridge.ha
        page = request.query.get("page", HOME)
        if page != HOME and page not in config.pages:
            page = HOME
        running = self.bridge.config
        shown = running.keys_on(page) if page == HOME or page in running.pages else {}
        keys, dials, buttons = config.keys_on(page), config.dials_on(page), config.buttons_on(page)
        return web.json_response(
            {
                "version": version,
                "page": page,
                "pages": [
                    {
                        "name": name,
                        "title": config.title(name),
                        "named": (config.home_title if name == HOME else config.pages[name].title)
                        or "",
                        "sub": config.is_sub(name),
                        "openedFrom": _openers(config, name),
                        "icon": config.icon_on(name) or "",
                        "dot": _dot(config.dot_on(name)),
                        "watched": sorted(activity.watched(config, name)),
                    }
                    for name in (HOME, *config.pages)
                ],
                "error": error,
                "commands": ha.commands if ha.online else None,  # whether automations reach us
                "deck": self.bridge.deck.connected,
                "ha": "offline" if not ha.online else "starting" if ha.starting else "online",
                "keys": [
                    {
                        "index": index,
                        "stamp": self.bridge.stamp(index, page) if index in shown else None,
                        "binding": _described(keys.get(index)),
                        "fixed": index == 0 and config.is_sub(page),  # the Back key
                    }
                    for index in range(LCD_KEYS)
                ],
                "dials": [
                    self._dial(index, dials.get(index))
                    | {"own": page != HOME and config.scope("dials", page, index) == page}
                    for index in range(DIALS)
                ],
                "buttons": [
                    self._button(index, buttons.get(index))
                    | {"own": page != HOME and config.scope("buttons", page, index) == page}
                    for index in range(BUTTONS)
                ],
                "window": self._window(config, page),
                "clipboard": _clipboard(self._clip),
                "brightness": config.brightness,
                "behaviour": behaviour(config),
                "connection": {
                    "url": str(config.ha_url),
                    "hasToken": str(config.ha_token) not in ("", TOKEN_PLACEHOLDER),
                    "problem": self.bridge.problem,
                },
            }
        )  # fmt: skip

    def _window(self, config: BridgeConfig, page: str) -> dict:
        settings = config.window_settings()
        running = self.bridge.config
        look = None
        if page == HOME or page in running.pages:
            look = self.bridge.window_look(page)
        shows = {NowPlaying: "playing", Readings: "values", NowWeather: "weather"}.get(
            type(look), CLOCK
        )
        return {
            "on": settings is not None,
            "views": list(settings.views if settings else VIEWS),
            "player": (settings and settings.player) or "",
            "weather": (settings and settings.weather) or "",
            "preferred": config.window_on(page) or "",
            "own": page == HOME or config.pages[page].values is not None,
            "values": [
                {
                    "entity": value.entity,
                    "label": value.label or "",
                    "icon": value.icon or "",
                    "min": value.low,
                    "max": value.high,
                }
                for value in config.values_on(page)
            ],
            # of this page itself; empty: that of the first page
            "style": config.style_on(page)
            if page == HOME
            else config.pages[page].values_style or "",
            "shows": shows,
            "stamp": None if look is None else format(hash(look) & 0xFFFFFFFF, "08x"),
        }

    async def _window_picture(self, request: web.Request) -> web.Response:
        picture = self.bridge.window_picture(request.query.get("page", HOME))
        if picture is None:
            return _problem(404, "The window shows the deck's clock")
        return web.Response(body=picture, content_type="image/png")

    def _dial(self, index: int, binding: KeyBinding | None) -> dict:
        if binding is None:
            return {"index": index, "binding": None, "glyph": icons.glyph("plus")}
        rotate, press = binding.rotate or {}, binding.press
        turn = rotate.get("entity", "")
        if press is None:
            action = "none"
        else:
            action = "same" if press == {"entity": turn} else "other"
        described = {
            "turn": turn,
            "step": rotate.get("step"),
            "adjust": rotate.get("adjust") or "",
            "press": action,
            "pressEntity": press["entity"] if press and action == "other" else "",
            "label": binding.label or "",
            **_icon(binding),
            "hold": binding.hold,
        }
        entity = turn or (press or {}).get("entity")
        glyph = self._glyph(entity, binding.icon) if entity else icons.glyph("plus")
        return {"index": index, "binding": described, "glyph": glyph}

    def _button(self, index: int, binding: KeyBinding | None) -> dict:
        if binding is None or not (binding.tap or binding.page):
            return {"index": index, "binding": None, "glyph": icons.glyph("plus")}
        tap = binding.tap or {}
        described = {
            "entity": tap.get("entity", ""),
            "service": tap.get("service"),
            "page": binding.page or "",
            "label": binding.label or "",
            "hold": binding.hold,
        }
        if binding.page:
            icon = self.bridge.move_look(binding).icon.removeprefix(icons.PREFIX)
            return {"index": index, "binding": described, "glyph": icons.glyph(icon)}
        return {"index": index, "binding": described, "glyph": self._glyph(tap["entity"], None)}

    def _glyph(self, entity_id: str, configured: str | None) -> str:
        """The icon the editor shows for a control that has no screen."""
        state = self.bridge.ha.get_state(entity_id)
        own = state.get("attributes", {}).get("icon") if state else None
        mine = icons.known(configured)
        name = icons.choose(actions.domain_of(entity_id), "on", mine, own)
        return icons.glyph(name or "plus")

    async def _entities(self, request: web.Request) -> web.Response:
        """What can be acted on; with ?read=1, also what can only be read."""
        wanted = _DOMAINS | _READ_ONLY if request.query.get("read") else _DOMAINS
        codes = AlarmCodes(self.store.path.parent)
        try:
            stored_codes = await asyncio.to_thread(codes.read)
            code_error = None
        except CodeStoreError as error:
            stored_codes = {}
            code_error = str(error)
        found = []
        for state in self.bridge.ha.states():
            entity_id = state["entity_id"]
            domain = actions.domain_of(entity_id)
            if domain not in wanted:
                continue
            name = state.get("attributes", {}).get("friendly_name")
            usual = actions.default_service(domain)
            reason = actions.risk(domain, usual, state)
            offered = [
                {
                    "service": service,
                    "text": text,
                    "label": actions.COMMANDS.get(service, ("",))[0],  # drawn on the key
                    "risk": actions.risk(domain, service or usual, state),
                }
                for service, text in actions.offered(domain, state)
            ]
            code = None
            if domain == "alarm_control_panel":
                format_ = state.get("attributes", {}).get("code_format")
                code = {
                    "needed": bool(format_),
                    "format": format_ if isinstance(format_, str) else None,
                    "set": entity_id in stored_codes,
                    **({"error": code_error} if code_error else {}),
                }
            found.append(
                {
                    "code": code,
                    "id": entity_id,
                    "name": str(name or ""),
                    "domain": domain,
                    "actionable": domain in _DOMAINS,
                    "risk": reason,
                    "actions": offered,
                    "knobs": list(params.offered(domain, state))
                    if domain in params.PARAMETERS
                    else [],
                    "colorTemp": domain == "light"
                    and knobs.may_have(domain, state, knobs.COLOR_TEMP),
                }
            )
        return web.json_response(sorted(found, key=lambda entity: entity["id"]))

    async def _icons(self, request: web.Request) -> web.Response:
        wanted = request.query.get("q", "").removeprefix(icons.PREFIX).strip().lower()[:40]
        names = icons.search(wanted, _ICON_LIMIT) if wanted else []
        return web.json_response(
            [{"name": icons.PREFIX + name, "glyph": icons.glyph(name)} for name in names]
        )

    async def _picture(self, request: web.Request) -> web.Response:
        page = request.query.get("page", HOME)
        picture = self.bridge.picture(int(request.match_info["key"]), page)
        if picture is None:
            return _problem(404, "That key is empty")
        return web.Response(body=picture, content_type="image/png")

    async def _preview(self, request: web.Request) -> web.Response:
        body = await _body(request)
        index = body.get("index")
        if not isinstance(index, int) or not 0 <= index < LCD_KEYS:
            return _problem(400, "That key does not exist")
        try:
            form, page = _form(body), _page(body.get("page"))
            config = self.bridge.config
            if page != HOME and page not in config.pages:
                page = HOME
            current = config.keys_on(page).get(index)
            binding = BridgeConfig._parse_key("preview", form.preview(current))
        except ValueError as error:
            return _problem(400, str(error))
        headers = {"X-Level": self.bridge.level_support(binding, page)}
        if self.bridge.name_cut(binding, page):
            headers["X-Name"] = "cut"
        return web.Response(
            body=self.bridge.preview(binding, page, held=body.get("held") is True),
            content_type="image/png",
            headers=headers,
        )

    async def _preview_window(self, request: web.Request) -> web.Response:
        """The wide window as the form has it, without saving anything."""
        body = await _body(request)
        try:
            view = body.get("view")
            if view not in (PLAYING, VALUES, WEATHER):
                raise ValueError("view: use playing, values or weather")
            player, weather = body.get("player", ""), body.get("weather", "")
            if not isinstance(player, str) or not isinstance(weather, str):
                raise ValueError("player and weather: missing or of the wrong kind")
            values, style = body.get("values"), body.get("style", "")
            if not isinstance(values, (list, type(None))):
                raise ValueError("values: missing or of the wrong kind")
            if not isinstance(style, str):
                raise ValueError("style: missing or of the wrong kind")
            form = ValuesForm(values, "", style)
            form.check()
        except ValueError as error:
            return _problem(400, str(error))
        config = self.bridge.config
        if values is None:
            chosen = tuple(config.values_on(HOME))
        else:
            chosen = tuple(
                WindowValue(
                    value["entity"],
                    value.get("label") or None,
                    value.get("icon") or None,
                    value.get("min"),
                    value.get("max"),
                )
                for value in values
            )
        try:
            picture = self.bridge.window_preview(
                view, style or config.style_on(HOME), chosen, player, weather
            )
        except ValueError as why:
            return _problem(404, str(why))
        return web.Response(body=picture, content_type="image/png")

    async def _undo(self, request: web.Request) -> web.Response:
        body = await _body(request)
        return await self._write(self.store.undo, (), body.get("version"), "last change undone")

    # --- backup and diagnostics ---

    async def _backup(self, request: web.Request) -> web.Response:
        try:
            text = await asyncio.to_thread(self.store.export)
        except ValueError as error:
            return _problem(400, str(error))
        return _download(f"deckha-backup-{date.today()}.yaml", text)

    async def _check_restore(self, request: web.Request) -> web.Response:
        chosen = await _upload(request)
        try:
            found = await asyncio.to_thread(self.store.inspect, chosen)
        except ValueError as error:
            return _problem(400, str(error))
        return web.json_response(found)

    async def _restore(self, request: web.Request) -> web.Response:
        chosen = await _upload(request)
        version = request.query.get("version")
        return await self._write(self.store.restore, (chosen,), version, "setup restored")

    async def _diagnostics(self, request: web.Request) -> web.Response:
        # Replacing many names takes a Pi a while: the deck must not wait for it.
        text = await asyncio.to_thread(report.build, self.bridge, self.store.path, self.memory)
        return _download(f"deckha-diagnostics-{date.today()}.txt", text)

    # --- the host ---

    @property
    def can_restart(self) -> bool:
        """Only under systemd: it starts the service again when it stops. Alone, it would end."""
        return self.on_restart is not None and "INVOCATION_ID" in os.environ

    async def _system(self, request: web.Request) -> web.Response:
        found = await asyncio.to_thread(system.status, "/", ["/", str(self.store.path.parent)])
        found["service"] = {
            "version": __version__,
            "running": int(time.monotonic() - self.bridge.started),
            "canRestart": self.can_restart,
        }
        return web.json_response(found)

    async def _update(self, request: web.Request) -> web.Response:
        return web.json_response(await self.updates.check(request.query.get("force") == "1"))

    async def _log(self, request: web.Request) -> web.Response:
        lines = self.memory.lines() if self.memory else []
        try:
            count = min(max(int(request.query.get("lines", "200")), 1), report.LINES)
        except ValueError:
            return _problem(400, "lines: not a number")
        return web.json_response({"lines": lines[-count:], "kept": len(lines)})

    async def _restart(self, request: web.Request) -> web.Response:
        if not self.can_restart:
            return _problem(409, "DeckHA is not run by the system service here: restart it by hand")
        logger.info("Restart asked from the editor")
        asyncio.get_running_loop().call_later(0.5, self.on_restart)  # after the answer is out
        return web.json_response({"restarting": True}, status=202)

    # --- changing ---

    async def _save(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            form, page = _form(body), _page(body.get("page"))
            await self._check_service(form, "keys", int(request.match_info["key"]), page)
        except ValueError as error:
            return _problem(400, str(error))
        return await self._write_key(request, form, body.get("version"), page)

    async def _remove(self, request: web.Request) -> web.Response:
        page = request.query.get("page", HOME)
        return await self._write_key(request, None, request.query.get("version"), page)

    async def _write_key(
        self, request: web.Request, form: KeyForm | None, version: object, page: str
    ) -> web.Response:
        key = int(request.match_info["key"])
        done = f"key {key} {'saved' if form else 'removed'}"
        return await self._write(self.store.save_key, (key, form), version, done, page=page)

    async def _check_service(self, form: KeyForm, section: str, index: int, page: str) -> None:
        """Only the offered actions can be chosen; one written by hand may stay."""
        if not form.service:
            return
        domain = actions.domain_of(form.entity)
        if any(form.service == service for service, _ in actions.CHOICES.get(domain, ())):
            return
        config = (await asyncio.to_thread(self.store.read)).config
        if page == HOME or page in config.pages:
            current = getattr(config, f"{section}_on")(page).get(index)
            tap = (current.tap if current else None) or {}
            if form.service == tap.get("service") and tap.get("entity") == form.entity:
                return
        raise ValueError("That action is not offered for this entity")

    async def _save_dial(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            form, page = _dial_form(body), _page(body.get("page"))
        except ValueError as error:
            return _problem(400, str(error))
        return await self._write_dial(request, form, body.get("version"), page)

    async def _remove_dial(self, request: web.Request) -> web.Response:
        page = request.query.get("page", HOME)
        return await self._write_dial(request, None, request.query.get("version"), page)

    async def _write_dial(
        self, request: web.Request, form: DialForm | None, version: object, page: str
    ) -> web.Response:
        index = int(request.match_info["index"])
        done = f"knob {index} {'saved' if form else 'removed'}"
        return await self._write(self.store.save_dial, (index, form), version, done, page=page)

    async def _save_button(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            form, page = _button_form(body), _page(body.get("page"))
            await self._check_service(form, "buttons", int(request.match_info["index"]), page)
        except ValueError as error:
            return _problem(400, str(error))
        return await self._write_button(request, form, body.get("version"), page)

    async def _remove_button(self, request: web.Request) -> web.Response:
        page = request.query.get("page", HOME)
        return await self._write_button(request, None, request.query.get("version"), page)

    async def _write_button(
        self, request: web.Request, form: KeyForm | None, version: object, page: str
    ) -> web.Response:
        index = int(request.match_info["index"])
        done = f"button {index} {'saved' if form else 'removed'}"
        return await self._write(self.store.save_button, (index, form), version, done, page=page)

    # --- pages ---

    async def _add_page(self, request: web.Request) -> web.Response:
        body = await _body(request)
        added: dict = {}

        def add(form: PageForm, version: str) -> BridgeConfig:
            config, added["name"] = self.store.add_page(form, version)
            return config

        try:
            form = _page_form(body)
        except ValueError as error:
            return _problem(400, str(error))
        return await self._write(add, (form,), body.get("version"), "page added", reply=added)

    async def _save_page(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            form = _page_form(body)
        except ValueError as error:
            return _problem(400, str(error))
        what = (request.match_info["name"], form)
        return await self._write(self.store.save_page, what, body.get("version"), "page saved")

    async def _remove_page(self, request: web.Request) -> web.Response:
        what = (request.match_info["name"],)
        version = request.query.get("version")
        return await self._write(self.store.delete_page, what, version, "page removed")

    async def _duplicate_page(self, request: web.Request) -> web.Response:
        body = await _body(request)
        added: dict = {}

        def duplicate(name: str, version: str) -> BridgeConfig:
            config, added["name"] = self.store.duplicate_page(name, version)
            return config

        what = (request.match_info["name"],)
        done = "page duplicated"
        return await self._write(duplicate, what, body.get("version"), done, reply=added)

    async def _reorder_page(self, request: web.Request) -> web.Response:
        body = await _body(request)
        before = body.get("before")
        if not isinstance(before, (str, type(None))):
            return _problem(400, "before: missing or of the wrong kind")
        what = (request.match_info["name"], before)
        return await self._write(self.store.reorder_page, what, body.get("version"), "page moved")

    # --- arranging controls ---

    async def _move(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            kind = _kind(body.get("kind"))
            what = (kind, _place(body.get("from")), _place(body.get("to")))
        except ValueError as error:
            return _problem(400, str(error))
        return await self._write(self.store.move, what, body.get("version"), f"{kind} moved")

    async def _copy(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            kind = _kind(body.get("kind"))
            clip = await asyncio.to_thread(self.store.copy, kind, *_place(body))
        except ValueError as error:
            return _problem(400, str(error))
        self._clip = clip
        return web.json_response(_clipboard(clip))

    async def _paste(self, request: web.Request) -> web.Response:
        body = await _body(request)
        clip = self._clip
        try:
            kind, place = _kind(body.get("kind")), _place(body)
            if clip is None:
                raise ValueError("Copy something first")
            if clip.section != kind:
                raise ValueError(f"What was copied is a {_KINDS[clip.section]}: paste it on one")
        except ValueError as error:
            return _problem(400, str(error))
        what = (clip, *place)
        return await self._write(self.store.paste, what, body.get("version"), f"{kind} pasted")

    # --- the wide window ---

    async def _save_window(self, request: web.Request) -> web.Response:
        body = await _body(request)
        try:
            form, page, values = _window_forms(body)
        except ValueError as error:
            return _problem(400, str(error))
        save, version = self.store.save_window, body.get("version")
        return await self._write(save, (form,), version, "window saved", page=page, values=values)

    async def _set_code(self, request: web.Request) -> web.Response:
        """Keep the code of an alarm panel. It is never sent back: only whether there is one."""
        body = await _body(request)
        code = body.get("code")
        if not isinstance(code, str):
            return _problem(400, "code: write the code of the alarm panel")
        try:
            async with self._saving_code:
                codes = AlarmCodes(self.store.path.parent)
                await asyncio.to_thread(codes.set, request.match_info["entity"], code)
        except ValueError as error:
            return _problem(400, str(error))
        except OSError:
            return _problem(500, _CODE_NOT_WRITTEN)
        return web.json_response({"ok": True, "set": True, "message": "alarm code saved"})

    async def _clear_code(self, request: web.Request) -> web.Response:
        try:
            async with self._saving_code:
                codes = AlarmCodes(self.store.path.parent)
                await asyncio.to_thread(codes.clear, request.match_info["entity"])
        except OSError:
            return _problem(500, _CODE_NOT_WRITTEN)
        return web.json_response({"ok": True, "set": False, "message": "alarm code removed"})

    async def _brightness(self, request: web.Request) -> web.Response:
        body = await _body(request)
        level = body.get("brightness")
        if type(level) is not int:
            return _problem(400, "brightness: use a number from 0 to 100")
        save = self.store.save_brightness
        return await self._write(save, (level,), body.get("version"), "brightness saved")

    async def _behaviour(self, request: web.Request) -> web.Response:
        body = await _body(request)
        form = BehaviourForm(
            body.get("standby"), body.get("homeAfter"), body.get("rules"), body.get("knobSeconds")
        )
        save = self.store.save_behaviour
        return await self._write(save, (form,), body.get("version"), "rest and pages saved")

    async def _write(
        self,
        save: Callable[..., BridgeConfig],
        what: tuple,
        version: object,
        done: str,
        reply: dict | None = None,
        **where: object,
    ) -> web.Response:
        async with self._saving:
            try:
                config = await asyncio.to_thread(save, *what, str(version), **where)
            except StaleConfig as error:
                return _problem(409, str(error))
            except ValueError as error:
                return _problem(400, str(error))
            running = self.bridge.config
            if (config.ha_url, config.ha_token) != (running.ha_url, running.ha_token):
                if self.bridge.problem is None:
                    logger.warning(
                        "The Home Assistant settings changed: restart DeckHA to use them"
                    )
                config.ha_url, config.ha_token = running.ha_url, running.ha_token
            self.bridge.apply_config(config)
        logger.info("Web editor: %s", done)
        return web.json_response(reply or {})

    async def _connection(self, request: web.Request) -> web.Response:
        """Try the Home Assistant address and token, and use them only if they work."""
        body = await _body(request)
        url, token, version = body.get("url"), body.get("token"), str(body.get("version"))
        if not isinstance(url, str) or not isinstance(token, str):
            return _problem(400, "Give the address and the token")
        url, token = url.strip().rstrip("/"), token.strip()
        async with self._saving:
            try:
                stored = await asyncio.to_thread(self.store.read)
                if stored.version != version:
                    raise StaleConfig("keys.yaml has changed: reload the page and try again")
                if not token:
                    # The stored token only ever goes to the address it was saved with.
                    if url != str(stored.config.ha_url).rstrip("/"):
                        raise ValueError("To change the address, paste the token again")
                    token = str(stored.config.ha_token)
                _check_connection(url, token)
            except StaleConfig as error:
                return _problem(409, str(error))
            except ValueError as error:
                return _problem(400, str(error))
            clock = asyncio.get_running_loop().time()
            if clock < self._next_test:
                wait = math.ceil(self._next_test - clock)
                return web.json_response(
                    {"error": f"Wait {wait} s before testing again", "wait": wait}, status=429
                )
            self._next_test = clock + self._connection_pause
            if problem := await _try_connection(url, token):
                logger.warning("Web editor: a Home Assistant connection did not work")
                return _problem(400, problem)
            try:
                config = await asyncio.to_thread(self.store.save_connection, url, token, version)
            except StaleConfig as error:
                return _problem(409, str(error))
            except ValueError as error:
                return _problem(400, str(error))
            self.bridge.apply_config(config)
            await self.bridge.connect(url, token)
        logger.info("Web editor: Home Assistant connection saved")
        return web.json_response({})


_KNOB_NUMBERS = tuple(str(index) for index in range(DIALS))
_KINDS = {"keys": "key", "dials": "knob", "buttons": "button"}


def _openers(config: BridgeConfig, name: str) -> list[str]:
    """The titles of the pages that have a key or a button leading to a sub-page."""
    if not config.is_sub(name):
        return []
    found = []
    for page in (HOME, *config.pages):
        buttons = config.buttons_on(page)
        own = [b for i, b in buttons.items() if config.scope("buttons", page, i) == page]
        if page != name and any(b.page == name for b in (*config.keys_on(page).values(), *own)):
            found.append(config.title(page))
    return found


def _kind(kind: object) -> str:
    if not isinstance(kind, str) or kind not in _KINDS:
        raise ValueError("kind: use keys, dials or buttons")
    return kind


def _place(data: object) -> tuple[str, int]:
    if not isinstance(data, dict) or type(data.get("index")) is not int:
        raise ValueError("Say which place: a page and a number")
    return _page(data.get("page")), data["index"]


def _clipboard(clip: Clip | None) -> dict | None:
    if clip is None:
        return None
    binding = clip.binding
    action = binding.tap or binding.rotate or binding.press or {}
    name = binding.label or action.get("entity") or binding.page or ""
    return {"kind": clip.section, "name": name}


def _check_connection(url: str, token: str) -> None:
    try:
        BridgeConfig(ha_url=url, ha_token=token).require_connection()
    except ValueError as error:
        text = str(error).removeprefix("home_assistant.")
        raise ValueError(text.replace("url", "Address", 1).replace("token", "Token", 1)) from None


async def _try_connection(url: str, token: str) -> str | None:
    """What is wrong with this connection, or None. Replies are never quoted."""
    try:
        await fetch_states(url, token)
    except HAAuthError:
        return "Home Assistant rejected this token. Create a new long-lived token and paste it."
    except HAUnavailableError:
        return "Home Assistant does not answer at that address"
    except Exception as error:
        logger.debug("Connection test failed (%s)", type(error).__name__)
        return "That address does not answer like Home Assistant"
    return None


def _icon(binding: KeyBinding) -> dict:
    own_file = bool(binding.icon) and not binding.icon.startswith(icons.PREFIX)
    return {"icon": "" if own_file else binding.icon or "", "customIcon": own_file}


def _described(binding: KeyBinding | None) -> dict | None:
    if binding is None:
        return None
    tap = binding.tap or {}
    return {
        "entity": tap.get("entity", ""),
        "service": tap.get("service"),
        "show": binding.show or "",
        "page": binding.page or "",
        "label": binding.label or "",
        **_icon(binding),
        "style": binding.style or "",
        "adjust": binding.adjust or "",
        "knobs": {str(index): param for index, param in sorted(binding.knobs.items())},
        "activate": binding.activate or "",
        "hold": binding.hold,
        "hide": list(binding.hide),
        "order": list(binding.order),
    }


def _form(body: dict) -> KeyForm:
    form = KeyForm(
        entity=body.get("entity", ""),
        label=body.get("label", ""),
        icon=body.get("icon"),
        style=body.get("style", ""),
        hold=body.get("hold", False),
        service=body.get("service"),
        page=body.get("page_to", ""),
        hide=body.get("hide"),
        order=body.get("order"),
        adjust=body.get("adjust"),
        knobs=body.get("knobs"),
        activate=body.get("activate"),
        show=body.get("show"),
    )
    if isinstance(form.knobs, dict) and not all(
        index in _KNOB_NUMBERS and isinstance(param, str) for index, param in form.knobs.items()
    ):
        raise ValueError("knobs: missing or of the wrong kind")
    optional = (str, type(None))
    parts = (list, type(None))
    _checked(
        form, entity=str, label=str, icon=optional, style=str, hold=bool, service=optional,
        page=str, hide=parts, order=parts, adjust=optional, knobs=(dict, type(None)),
        activate=optional, show=optional,
    )  # fmt: skip
    if not (form.entity or form.page or form.show):
        raise ValueError("Choose an entity to show, an action, or a page")
    return form


def _button_form(body: dict) -> KeyForm:
    form = KeyForm(
        entity=body.get("entity", ""),
        label=body.get("label", ""),
        hold=body.get("hold", False),
        service=body.get("service"),
        page=body.get("page_to", ""),
    )
    _checked(form, entity=str, label=str, hold=bool, service=(str, type(None)), page=str)
    if not (form.entity or form.page):
        raise ValueError("Choose the entity this button acts on, or a page")
    return form


def _page(name: object) -> str:
    """The page a change is for."""
    if name is None:
        return HOME
    if not isinstance(name, str):
        raise ValueError("page: missing or of the wrong kind")
    return name


def _dot(chosen: tuple[str, ...] | None) -> bool | list[str]:
    """What lights the dot of a page, as the editor writes it back."""
    return True if chosen is None else list(chosen) or False


def _page_form(body: dict) -> PageForm:
    form = PageForm(
        title=body.get("title", ""),
        sub=body.get("sub", False),
        icon=body.get("icon"),
        dot=body.get("dot"),
    )
    if isinstance(form.dot, list) and not all(isinstance(one, str) for one in form.dot):
        raise ValueError("dot: missing or of the wrong kind")
    _checked(form, title=str, sub=bool, icon=(str, type(None)), dot=(bool, list, type(None)))
    form.title = form.title.strip()
    return form


def _dial_form(body: dict) -> DialForm:
    form = DialForm(
        turn=body.get("turn", ""),
        step=body.get("step"),
        press=body.get("press", "same"),
        press_entity=body.get("pressEntity", ""),
        label=body.get("label", ""),
        icon=body.get("icon"),
        hold=body.get("hold", False),
        adjust=body.get("adjust"),
    )
    if isinstance(form.step, bool):
        raise ValueError("step: use a positive number")
    return _checked(
        form,
        turn=str,
        step=(int, float, type(None)),
        press=str,
        press_entity=str,
        label=str,
        icon=(str, type(None)),
        hold=bool,
        adjust=(str, type(None)),
    )


def _window_forms(body: dict) -> tuple[WindowForm, str, ValuesForm]:
    views, player = body.get("views"), body.get("player", "")
    weather = body.get("weather", "")
    values, preferred = body.get("values"), body.get("preferred", "")
    style = body.get("style")
    for name, value, kinds in (
        ("views", views, list),
        ("player", player, str),
        ("weather", weather, str),
        ("preferred", preferred, str),
        ("values", values, (list, type(None))),
        ("style", style, (str, type(None))),
    ):
        if not isinstance(value, kinds):
            raise ValueError(f"{name}: missing or of the wrong kind")
    if not all(isinstance(view, str) for view in views):
        raise ValueError("views: missing or of the wrong kind")
    forms = WindowForm(views, player, weather), ValuesForm(values, preferred, style)
    for form in forms:
        form.check()
    return forms[0], _page(body.get("page")), forms[1]


def _checked(form, **kinds):
    values = asdict(form)
    for name, kind in kinds.items():
        if not isinstance(values[name], kind):
            raise ValueError(f"{name}: missing or of the wrong kind")
    form.check()
    return form


async def _upload(request: web.Request) -> bytes:
    """A chosen file, read up to just past the largest accepted: other requests are smaller."""
    data = bytearray()
    async for piece in request.content.iter_chunked(65536):
        data += piece
        if len(data) > backup.LIMIT:
            break
    return bytes(data)


def _download(name: str, text: str) -> web.Response:
    return web.Response(
        text=text,
        content_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


async def _body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _problem(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


def _is_local(host: str) -> bool:
    name = urlsplit(f"//{host}").hostname or ""
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return bool(name) and ("." not in name or name.endswith(_LOCAL_NAMES))
    return True
