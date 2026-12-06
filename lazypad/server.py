"""Web server: serves the phone dashboard and receives its commands over a WebSocket."""

import asyncio
import io
import json
import logging
import os
import subprocess
import time
from pathlib import Path

import qrcode
import qrcode.image.svg
from aiohttp import ClientConnectorError, ClientSession, ClientTimeout, WSMsgType, web

from . import config as config_mod
from . import netinfo
from .control import Controller, has_permission, request_permission
from .volume import Volume

log = logging.getLogger("lazypad")

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
VOLUME_POLL_SECONDS = 3
MAX_PIN_FAILURES = 5
PIN_LOCKOUT_SECONDS = 60
ACCESSIBILITY_SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


def _qr_svg(text: str) -> str:
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, border=0, box_size=10)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


class Lazypad:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.pin = str(cfg["pin"])
        self.port = int(cfg["port"])
        self.idle_limit = int(cfg["idle_stop_minutes"]) * 60
        self.controller = Controller()
        self.volume = Volume()
        self.clients: set[web.WebSocketResponse] = set()
        self.last_activity = time.monotonic()
        self.stop_event = asyncio.Event()
        self.stop_reason = "stopped"
        self._failures: dict[str, tuple[int, float]] = {}
        self._last_volume_state: tuple | None = None
        self._last_permission = has_permission()

    # ---- lifecycle ---------------------------------------------------------

    def stop(self, reason: str) -> None:
        self.stop_reason = reason
        self.stop_event.set()

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    async def idle_watchdog(self) -> None:
        while not self.stop_event.is_set():
            await asyncio.sleep(30)
            if time.monotonic() - self.last_activity >= self.idle_limit:
                log.info("No activity for %d minutes, stopping", self.idle_limit // 60)
                self.stop("idle")

    async def volume_poller(self) -> None:
        while not self.stop_event.is_set():
            await asyncio.sleep(VOLUME_POLL_SECONDS)
            if self.clients:
                await self.volume.refresh()
                await self.broadcast_volume()
                allowed = has_permission()
                if allowed != self._last_permission:
                    self._last_permission = allowed
                    for ws in list(self.clients):
                        await self._send(ws, {"t": "permission", "ok": allowed})

    async def broadcast_volume(self, force: bool = False) -> None:
        state = (self.volume.level, self.volume.muted)
        if not force and state == self._last_volume_state:
            return
        self._last_volume_state = state
        msg = {"t": "volume", "level": state[0], "muted": state[1]}
        for ws in list(self.clients):
            await self._send(ws, msg)

    async def say_goodbye(self) -> None:
        for ws in list(self.clients):
            await self._send(ws, {"t": "bye", "reason": self.stop_reason})
            await ws.close()

    @staticmethod
    async def _send(ws: web.WebSocketResponse, msg: dict) -> None:
        try:
            await ws.send_json(msg)
        except (ConnectionError, RuntimeError):
            pass

    # ---- access control ----------------------------------------------------

    @web.middleware
    async def local_only(self, request: web.Request, handler):
        if not netinfo.is_local_network(request.remote):
            raise web.HTTPForbidden(text="Lazypad only accepts devices on your local network.")
        response = await handler(request)
        if request.path.startswith("/static/"):
            # Re-check on every load (cheap 304 when unchanged), so updated files show up at once.
            response.headers["Cache-Control"] = "no-cache"
        return response

    async def favicon(self, request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "icons/favicon-64.png", headers={"Content-Type": "image/png"})

    def _require_loopback(self, request: web.Request) -> None:
        if not netinfo.is_loopback(request.remote):
            raise web.HTTPForbidden(text="This page is only available on the Mac itself.")

    def _locked_out(self, ip: str) -> bool:
        count, until = self._failures.get(ip, (0, 0.0))
        return count >= MAX_PIN_FAILURES and time.monotonic() < until

    def _record_failure(self, ip: str) -> None:
        count, until = self._failures.get(ip, (0, 0.0))
        if time.monotonic() >= until:
            count = 0
        self._failures[ip] = (count + 1, time.monotonic() + PIN_LOCKOUT_SECONDS)

    # ---- pages -------------------------------------------------------------

    async def index(self, request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    async def connect_page(self, request: web.Request) -> web.FileResponse:
        self._require_loopback(request)
        return web.FileResponse(WEB_DIR / "connect.html", headers={"Cache-Control": "no-cache"})

    async def connect_info(self, request: web.Request) -> web.Response:
        self._require_loopback(request)
        name = netinfo.bonjour_name()
        ip = netinfo.lan_ip()
        urls = {}
        if name:
            urls["name"] = f"http://{name}:{self.port}/#pin={self.pin}"
        if ip:
            urls["ip"] = f"http://{ip}:{self.port}/#pin={self.pin}"
        return web.json_response(
            {
                "pin": self.pin,
                "port": self.port,
                "name": name,
                "ip": ip,
                "urls": urls,
                "qr": {k: _qr_svg(v) for k, v in urls.items()},
                "permission": has_permission(),
                "clients": len(self.clients),
                "idle_stop_minutes": self.idle_limit // 60,
            }
        )

    async def api_stop(self, request: web.Request) -> web.Response:
        self._require_loopback(request)
        self.stop("stopped")
        return web.json_response({"ok": True})

    async def api_open_accessibility(self, request: web.Request) -> web.Response:
        self._require_loopback(request)
        request_permission()
        subprocess.Popen(["open", ACCESSIBILITY_SETTINGS])
        return web.json_response({"ok": True})

    # ---- phone connection --------------------------------------------------

    async def websocket(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        ip = request.remote or "?"
        authed = False
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue
                if not authed:
                    authed = await self._authenticate(ws, ip, data)
                    if not authed:
                        break
                    continue
                self.touch()
                await self._handle(data)
        finally:
            self.clients.discard(ws)
            self.controller.release_all()
            if authed:
                log.info("Phone disconnected (%s)", ip)
        return ws

    async def _authenticate(self, ws: web.WebSocketResponse, ip: str, data: dict) -> bool:
        if data.get("t") != "auth":
            return False
        if self._locked_out(ip):
            await self._send(ws, {"t": "auth", "ok": False, "error": "locked"})
            return False
        if str(data.get("pin", "")) != self.pin:
            self._record_failure(ip)
            await self._send(ws, {"t": "auth", "ok": False, "error": "pin"})
            return False
        self._failures.pop(ip, None)
        self.clients.add(ws)
        self.touch()
        log.info("Phone connected (%s)", ip)
        await self._send(ws, {"t": "auth", "ok": True, "permission": has_permission()})
        await self.volume.refresh()
        await self._send(ws, {"t": "volume", "level": self.volume.level, "muted": self.volume.muted})
        return True

    async def _handle(self, data: dict) -> None:
        c = self.controller
        t = data.get("t")
        try:
            if t == "move":
                c.move(float(data["dx"]), float(data["dy"]))
            elif t == "scroll":
                c.scroll(float(data["dx"]), float(data["dy"]))
            elif t == "click":
                c.click("right" if data.get("b") == "right" else "left")
            elif t == "down":
                c.mouse_down()
            elif t == "up":
                c.mouse_up()
            elif t == "key":
                mods = tuple(m for m in data.get("mods", []) if isinstance(m, str))
                c.key(str(data["k"]), mods)
            elif t == "text":
                c.type_text(str(data["s"])[:500])
            elif t == "media":
                c.media(str(data["k"]))
            elif t == "volume":
                self.volume.set_level(int(data["level"]))
                self._last_volume_state = (self.volume.level, self.volume.muted)
            elif t == "mute":
                await self.volume.set_muted(bool(data["muted"]))
                await self.broadcast_volume(force=True)
            elif t == "quit":
                self.stop("stopped")
            elif t == "ping":
                pass
        except (KeyError, TypeError, ValueError) as e:
            log.debug("Bad message %r: %s", data, e)

    # ---- app ---------------------------------------------------------------

    def make_app(self) -> web.Application:
        app = web.Application(middlewares=[self.local_only])
        app.router.add_get("/", self.index)
        app.router.add_get("/favicon.ico", self.favicon)
        app.router.add_get("/api/ping", lambda r: web.json_response({"app": "lazypad"}))
        app.router.add_get("/connect", self.connect_page)
        app.router.add_get("/api/connect-info", self.connect_info)
        app.router.add_post("/api/stop", self.api_stop)
        app.router.add_post("/api/open-accessibility", self.api_open_accessibility)
        app.router.add_get("/ws", self.websocket)
        app.router.add_static("/static/", WEB_DIR, append_version=False)
        return app


async def _probe(port: int) -> str | None:
    """What is already listening on the port: 'lazypad', 'other', or None."""
    try:
        async with ClientSession(timeout=ClientTimeout(total=1.5)) as s:
            async with s.get(f"http://127.0.0.1:{port}/api/ping") as r:
                data = await r.json(content_type=None)
                return "lazypad" if data.get("app") == "lazypad" else "other"
    except (ClientConnectorError, ConnectionError, asyncio.TimeoutError):
        return None
    except Exception:
        return "other"


def _notify(text: str) -> None:
    script = f"display notification {json.dumps(text)} with title \"Lazypad\""
    subprocess.Popen(["osascript", "-e", script])


async def run(open_page: bool = True) -> int:
    cfg = config_mod.load()
    lp = Lazypad(cfg)

    existing = await _probe(lp.port)
    if existing == "lazypad":
        log.info("Lazypad is already running, opening its page")
        subprocess.Popen(["open", f"http://localhost:{lp.port}/connect"])
        return 0
    if existing == "other":
        log.error("Port %d is used by another app", lp.port)
        _notify(f"Can't start: port {lp.port} is used by another app. Set another \"port\" in ~/.lazypad/config.json.")
        return 1

    runner = web.AppRunner(lp.make_app(), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "0.0.0.0", lp.port).start()
    except OSError as e:
        await runner.cleanup()
        log.error("Could not open port %d: %s", lp.port, e)
        _notify(f"Can't start: port {lp.port} is busy.")
        return 1
    try:
        await web.TCPSite(runner, "::", lp.port).start()
    except OSError:
        log.info("IPv6 not available, using IPv4 only")

    # Keep the Mac from idle-sleeping while Lazypad runs (the display may still sleep).
    caffeinate = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])

    lp.volume.start()
    tasks = [asyncio.create_task(lp.idle_watchdog()), asyncio.create_task(lp.volume_poller())]

    log.info("Lazypad running on port %d (%s, %s)", lp.port, netinfo.bonjour_name(), netinfo.lan_ip())
    if not has_permission():
        log.warning("Accessibility permission missing: the cursor and keys will not work yet")
        if open_page:
            request_permission()
    if open_page:
        subprocess.Popen(["open", f"http://localhost:{lp.port}/connect"])

    loop = asyncio.get_running_loop()
    import signal

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lp.stop, "stopped")

    await lp.stop_event.wait()
    log.info("Stopping (%s)", lp.stop_reason)
    await lp.say_goodbye()
    for t in tasks:
        t.cancel()
    await runner.cleanup()
    caffeinate.terminate()
    return 0
