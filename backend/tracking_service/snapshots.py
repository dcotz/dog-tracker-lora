"""Read-only dashboard delivery from the existing store and receiver."""

import asyncio
import time

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from .receiver import Receiver
from .state import Store


def install_snapshots(app: FastAPI, store: Store, radio: Receiver, local, allowed):
    """Register HTTP and live reads before the static mount.

    HTTP uses the app's viewer middleware. WebSocket upgrades bypass that
    middleware, so apply the same origin and viewer checks before accepting.
    """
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
