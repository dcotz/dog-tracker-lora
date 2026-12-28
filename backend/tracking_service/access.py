"""Separate, short-lived permission to configure the shared receiver."""
import asyncio
import hashlib
import secrets
import time

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, SecretStr


class Credentials(BaseModel):
    current: SecretStr
    replacement: SecretStr | None = None


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def install_access(app, db):
    db.execute("CREATE TABLE IF NOT EXISTS admin (id INTEGER PRIMARY KEY, salt BLOB, digest BLOB)")
    saved = db.execute("SELECT salt, digest FROM admin WHERE id=1").fetchone()
    setup = None
    if saved:
        print("Receiver configuration is password protected.", flush=True)
        print("For recovery stop the backend and run python -m backend.tracking_service --reset-password "
              "with the same data directory.", flush=True)
    else:
        # A visitor must not be able to claim an unconfigured LAN server.
        setup = secrets.token_urlsafe(12)
        print("Receiver setup code (private):", setup, flush=True)

    grants = {}
    mutex = asyncio.Lock()
    retry = 0

    def unlocked(request: Request):
        return grants.get(request.cookies.get("receiver_access"), 0) > time.monotonic()

    def require(request: Request):
        if not unlocked(request):
            raise HTTPException(403, "Unlock receiver settings in Settings")

    @app.get("/api/access")
    async def status(request: Request):
        return {"setup": not saved, "unlocked": unlocked(request)}

    @app.delete("/api/access")
    async def lock(request: Request, response: Response):
        grants.pop(request.cookies.get("receiver_access"), None)
        response.delete_cookie("receiver_access")

    @app.post("/api/access")
    async def authorize(data: Credentials, request: Request, response: Response):
        nonlocal saved, setup, retry
        current = data.current.get_secret_value()
        replacement = data.replacement.get_secret_value() if data.replacement else ""
        if len(current) > 256 or ((replacement or not saved) and not 10 <= len(replacement) <= 256):
            raise HTTPException(400, "Use a new password of 10–256 characters")
        async with mutex:
            if time.monotonic() < retry:
                raise HTTPException(429, "Wait a few seconds before trying again")
            if saved:
                candidate = await asyncio.to_thread(derive, current, saved[0])
                valid = secrets.compare_digest(candidate, saved[1])
            else:
                valid = secrets.compare_digest(current.encode(), setup.encode())
            if not valid:
                retry = time.monotonic() + 2
                raise HTTPException(403, "Incorrect password or setup code")
            if replacement:
                salt = secrets.token_bytes(16)
                digest = await asyncio.to_thread(derive, replacement, salt)
                with db:
                    db.execute("INSERT OR REPLACE INTO admin VALUES (1, ?, ?)", (salt, digest))
                saved, setup = (salt, digest), None
                grants.clear()
            for token in list(grants):
                if grants[token] <= time.monotonic():
                    del grants[token]
            grants.pop(request.cookies.get("receiver_access"), None)
            token = secrets.token_urlsafe(32)
            grants[token] = time.monotonic() + 900
            response.set_cookie("receiver_access", token, httponly=True, samesite="strict", max_age=900)

    return require
