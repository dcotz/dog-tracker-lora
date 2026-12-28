"""One foreground process per receiver. No reload or additional ASGI workers."""
import argparse
import ipaddress
import multiprocessing
import os
import socket
import sqlite3
from contextlib import closing, contextmanager, nullcontext, suppress
from pathlib import Path

import uvicorn
from radio import wifi
from radio.manager import RadioManager

from . import lan
from .selection import Endpoint
from .server import create_app


@contextmanager
def exclusive_host(directory, parser):
    # The server retains its verifier in memory. Serialize reset and startup
    # without holding a transaction on the live tracking database.
    try:
        lock = sqlite3.connect(directory / "dashboard.lock", timeout=0)
    except sqlite3.Error as exc:
        parser.error(f"Cannot open the data folder lock: {exc}")
    with closing(lock):
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.Error as exc:
            parser.error(f"Stop the backend before continuing ({exc})")
        yield


def reset_password(path, parser):
    """Clear only the local administrator verifier. Never create a database."""
    if not path.is_file():
        parser.error(f"No existing dashboard database at {path}")
    with exclusive_host(path.parent, parser):
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
                if not db.execute("SELECT 1 FROM admin WHERE id=1").fetchone():
                    print("No receiver password set. Start the backend for a setup code.")
                    return
                print(f"Reset receiver password in {path}")
                try:
                    answer = input("Type RESET to confirm: ")
                except (EOFError, KeyboardInterrupt):
                    answer = ""
                if answer != "RESET":
                    print("Cancelled. Nothing changed.")
                    return
                with db:
                    db.execute("DELETE FROM admin WHERE id=1")
        except sqlite3.Error as exc:
            parser.error(f"Could not reset the receiver password: {exc}")
    print("Receiver password cleared. Restart the backend for a new private setup code.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--reset-password", action="store_true",
                        help="Clear the receiver password locally with confirmation and exit")
    source.add_argument("--discover", choices=["wifi", "usb", "ble"])
    source.add_argument("--wifi", metavar="HOST")
    source.add_argument("--usb", metavar="PORT")
    source.add_argument("--ble", metavar="ADDRESS")
    parser.add_argument("--wifi-port", type=int, default=wifi.DEFAULT_PORT)
    parser.add_argument("--bind")
    parser.add_argument("--trusted-lan", action="store_true",
                        help="Allow guest viewing on one private network and advertise dogtracker.local")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".dog-tracking")
    args = parser.parse_args()
    path = args.data_dir / "dashboard.sqlite3"
    if args.reset_password:
        reset_password(path, parser)
        return
    if args.discover:
        devices = (RadioManager.discover_wifi() if args.discover == "wifi"
                   else RadioManager.discover(args.discover == "ble"))
        for device in devices:
            print(*device, sep=" | ")
        if not devices:
            print("No receivers found")
        return

    password = os.environ.get("DOG_TRACKER_TOKEN", "")
    try:
        if args.trusted_lan and password:
            parser.error("Unset DOG_TRACKER_TOKEN for guest viewing or omit --trusted-lan")
        args.bind = lan.choose_address(args.bind) if args.trusted_lan else (args.bind or "127.0.0.1")
        address = ipaddress.IPv4Address(args.bind)
        if args.bind != "127.0.0.1":
            wifi.require_local(address)
            if not args.trusted_lan and len(password) < 16:
                parser.error("Set DOG_TRACKER_TOKEN to at least 16 characters for LAN access")
        if not 1 <= args.port <= 65535:
            parser.error("Invalid port")
        if args.wifi:
            wifi.endpoint(args.wifi, args.wifi_port)
    except ValueError as exc:
        parser.error(str(exc))

    override = None
    if args.wifi or args.usb or args.ble:
        override = Endpoint(transport="wifi" if args.wifi else "usb" if args.usb else "ble",
                            address=args.wifi or args.usb or args.ble,
                            port=args.wifi_port if args.wifi else wifi.DEFAULT_PORT)

    args.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    host = lan.authority(args.bind, args.port)
    with exclusive_host(args.data_dir, parser):
        # Bind before advertising so a port conflict never points users at a different server.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            try:
                if os.name == "posix":
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((args.bind, args.port))
            except OSError as exc:
                parser.error(f"Cannot use {host}: {exc}")
            share = lan.advertise(args.bind, args.port) if args.trusted_lan else nullcontext()
            with share as alias:
                app = create_app(path, host, password, override, alias=alias)
                config = uvicorn.Config(app, host=args.bind, port=args.port,
                                        proxy_headers=False, access_log=False)
                if args.trusted_lan:
                    listener.listen()
                    lan.welcome(host, alias)
                else:
                    print(f"Dashboard: http://{host}", flush=True)
                uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    multiprocessing.freeze_support()
    with suppress(KeyboardInterrupt):
        main()
