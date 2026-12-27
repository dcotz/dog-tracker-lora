"""One foreground process per receiver. No reload or additional ASGI workers."""
import argparse
import ipaddress
import multiprocessing
import os
from pathlib import Path

import uvicorn
from radio import wifi
from radio.manager import RadioManager

from .selection import Endpoint
from .server import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--discover", choices=["wifi", "usb", "ble"])
    source.add_argument("--wifi", metavar="HOST")
    source.add_argument("--usb", metavar="PORT")
    source.add_argument("--ble", metavar="ADDRESS")
    parser.add_argument("--wifi-port", type=int, default=wifi.DEFAULT_PORT)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".dog-tracking")
    args = parser.parse_args()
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
        address = ipaddress.IPv4Address(args.bind)
        if args.bind != "127.0.0.1":
            wifi.require_local(address)
            if len(password) < 16:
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
    host = args.bind if args.port == 80 else f"{args.bind}:{args.port}"
    app = create_app(args.data_dir / "dashboard.sqlite3", host, password,
                     override)
    uvicorn.run(app, host=args.bind, port=args.port, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
