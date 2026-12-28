"""Host-side discovery and a single saved dashboard receiver."""
import asyncio
from typing import Literal

from pydantic import BaseModel, Field
from radio import wifi
from radio.manager import RadioManager

Transport = Literal["wifi", "usb", "ble"]


class Endpoint(BaseModel):
    transport: Transport
    address: str = Field(min_length=1, max_length=253)
    port: int = Field(default=wifi.DEFAULT_PORT, ge=1, le=65535)

    def connect(self, manager):
        if self.transport == "wifi":
            return manager.connect_wifi(self.address, self.port, skip_nodes=True)
        return manager.connect(self.address, self.transport == "ble", skip_nodes=True)


class Selection:
    """Only allow device paths and Bluetooth identifiers returned by the host."""
    def __init__(self, db, override):
        self.db = db
        db.execute("CREATE TABLE IF NOT EXISTS receiver (id INTEGER PRIMARY KEY, settings TEXT)")
        row = db.execute("SELECT settings FROM receiver WHERE id=1").fetchone()
        self.target = override or (Endpoint.model_validate_json(row[0]) if row else None)
        self.available = {}
        self.lock = asyncio.Lock()

    async def discover(self, transport):
        async with self.lock:
            if transport == "wifi":
                rows = await asyncio.to_thread(RadioManager.discover_wifi)
                return [dict(address=ip, port=port, name=name) for ip, port, name in rows]
            rows = await asyncio.to_thread(RadioManager.discover, transport == "ble")
            self.available[transport] = {address for address, _ in rows}
            return [dict(address=address, name=name) for address, name in rows]

    def save(self, target):
        if target:
            if target.transport == "wifi":
                wifi.endpoint(target.address, target.port)
            elif target != self.target and target.address not in self.available.get(target.transport, set()):
                raise ValueError("Refresh and select an available device")
        with self.db:
            self.db.execute("DELETE FROM receiver")
            if target:
                self.db.execute("INSERT INTO receiver VALUES (1, ?)", (target.model_dump_json(),))
        self.target = target
