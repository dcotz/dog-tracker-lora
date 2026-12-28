"""Same-origin command API and replaceable live snapshots."""
import asyncio
from contextlib import asynccontextmanager, suppress
import secrets
import time
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ROOT
from .selection import Endpoint, Transport
from .access import install_access
from .receiver import Receiver
from .state import Store


class RouteOptions(BaseModel):
    limit: int = Field(ge=1, le=1000, strict=True)
    fade: bool


class Profile(BaseModel):
    node: str = Field(pattern=r"^![0-9a-f]{8}$")
    name: str = Field(min_length=1, max_length=40)
    kind: Literal["Dog", "Person", "Base station"]
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")


class MapLabel(BaseModel):
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    node: str
    label: str = Field(max_length=40)


class Pin(BaseModel):
    node: str
    mode: Literal["auto", "manual", "gps"]
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)


class Broadcast(BaseModel):
    slot: int
    generation: str
    text: str = Field(min_length=1, max_length=200)


def create_app(path, host, password, override, *, alias=None):
    hosts = {host}
    if alias:
        # A final DNS root dot prevents search suffix expansion on some clients.
        name, separator, port = alias.partition(":")
        hosts.update((alias, name + "." + separator + port))
    store = Store(path)
    radio = Receiver(store, override)
    cookie = secrets.token_hex(32)

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(radio.run())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            store.db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    admin = [Depends(install_access(app, store.db))]

    def allowed(request):
        return not password or request.cookies.get("dashboard") == cookie

    def local(request):
        authority = request.headers.get("host")
        return authority in hosts and request.headers.get("origin") == "http://" + authority

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.headers.get("host") not in hosts or (request.method != "GET" and not local(request)):
            return Response(status_code=403)
        if request.url.path.startswith("/api/") and request.url.path != "/api/login" and not allowed(request):
            return Response(status_code=401)
        response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "X-Frame-Options": "DENY",
                                 "Referrer-Policy": "strict-origin"})
        return response

    @app.post("/api/login")
    async def login(request: Request):
        if not secrets.compare_digest(await request.body(), password.encode()):
            raise HTTPException(401, "Incorrect access token")
        response = Response(status_code=204)
        response.set_cookie("dashboard", cookie, httponly=True, samesite="strict")
        return response

    def snapshot():
        routes = {node: route for node, route in store.tracks.routes.items()
                  if node in store.profiles or node == radio.local_id}
        return dict(routes=routes, routeOptions=store.tracks.options,
                    profiles=store.profiles, observed=radio.observations(), receiver=radio.info(), messages=list(radio.messages))

    @app.get("/api/state")
    async def state():
        return dict(snapshot(), now=time.time())

    @app.websocket("/live")
    async def stream(ws: WebSocket):
        if not local(ws) or not allowed(ws):
            await ws.close()
            return
        await ws.accept()
        previous = None
        heartbeat = 0
        try:
            while True:
                # A slow browser may skip revisions but never holds up the radio.
                data = snapshot()
                data["profiles"] = store.profiles.copy()
                if data != previous or time.monotonic() >= heartbeat:
                    await ws.send_json(dict(data, now=time.time()))
                    previous = data
                    heartbeat = time.monotonic() + 10
                try:
                    event = await asyncio.wait_for(ws.receive(), timeout=.4)
                except asyncio.TimeoutError:
                    continue
                if event["type"] == "websocket.disconnect":
                    return
                # Commands only use REST. This stream is read-only.
                await ws.close(code=1008)
                return
        except (WebSocketDisconnect, OSError):
            return

    @app.put("/api/map-label", dependencies=admin)
    async def map_label(data: MapLabel):
        if not radio.local_id or radio.local_id != data.node:
            raise HTTPException(409, "Receiver changed. Check the selected radio.")
        store.set_map_label(data.node, data.label.strip(), data.color)

    @app.put("/api/pin", dependencies=admin)
    async def pin(data: Pin):
        if not radio.local_id or radio.local_id != data.node:
            raise HTTPException(409, "Receiver changed. Choose the point again.")
        if (data.lat is None) != (data.lon is None) or (data.mode == "manual" and data.lat is None):
            raise HTTPException(422, "Choose a point on the map first")
        store.set_pin(data.node, data.mode, data.lat, data.lon)

    @app.get("/api/discover/{transport}", dependencies=admin)
    async def discover(transport: Transport):
        try:
            return await radio.selection.discover(transport)
        except Exception as exc:
            raise HTTPException(503, "Discovery failed. Check host permissions and adapter.") from exc

    @app.put("/api/receiver", dependencies=admin)
    async def select(target: Endpoint):
        return change(target)

    @app.delete("/api/receiver", dependencies=admin)
    async def disconnect():
        return change(None)

    def change(target):
        try:
            radio.select(target)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(409, str(exc)) from exc
        return radio.info()

    @app.put("/api/route-options", dependencies=admin)
    async def route_options(options: RouteOptions):
        store.tracks.configure(options.limit, options.fade)

    @app.post("/api/routes/{node}/{action}", dependencies=admin)
    async def route_action(node: str, action: Literal["start", "stop", "clear"]):
        if node not in store.profiles and node != radio.local_id:
            raise HTTPException(404, "Node is no longer configured")
        store.tracks.control(node, action)

    @app.put("/api/profile", dependencies=admin)
    async def save(profile: Profile, create: bool = False):
        if not profile.name.strip() or profile.node in ("!00000000", "!ffffffff"):
            raise HTTPException(422, "Enter a name and a valid node ID")
        old = store.profiles.get(profile.node)
        if create == bool(old):
            raise HTTPException(409, "Node already registered" if old else "Profile removed")
        store.save({**(old or store.observed.get(profile.node) or {}), **profile.model_dump()})

    @app.delete("/api/profile/{node}", dependencies=admin)
    async def remove(node: str):
        store.observed.pop(node, None)
        store.delete(node)

    @app.post("/api/messages", dependencies=admin)
    async def broadcast(message: Broadcast):
        try:
            await radio.send(message.slot, message.text, message.generation)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except (ConnectionError, RuntimeError) as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"submitted": True}

    app.mount("/", StaticFiles(directory=ROOT / "apps/web", html=True))
    return app
