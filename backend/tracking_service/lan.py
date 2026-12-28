"""Opt-in sharing on one private IPv4 interface. No wildcard or public bind."""
import socket
import threading
import webbrowser
from contextlib import contextmanager
from ipaddress import IPv4Address

import ifaddr
import qrcode
from zeroconf import IPVersion, ServiceInfo, Zeroconf

from radio.wifi import LAN_NETWORKS

NAME = "dogtracker.local"


def choose_address(requested):
    """Ask rather than accidentally sharing on a VPN or virtual adapter."""
    # Explicit selection also works where OS adapter enumeration is restricted.
    # The socket bind verifies ownership before we publish the address.
    if requested:
        ip = IPv4Address(requested)
        if ip.is_link_local or not any(ip in net for net in LAN_NETWORKS):
            raise ValueError("Choose a private IPv4 address assigned to this computer")
        return requested
    choices = {}
    try:
        adapters = ifaddr.get_adapters()
    except OSError as exc:
        raise ValueError("Cannot list adapters. Specify --bind with this computer's private IPv4") from exc
    for adapter in adapters:
        for entry in adapter.ips:
            if entry.is_IPv4:
                ip = IPv4Address(entry.ip)
                if not ip.is_link_local and any(ip in net for net in LAN_NETWORKS):
                    choices[entry.ip] = adapter.nice_name
    if not choices:
        raise ValueError("Join your private Wi-Fi or Ethernet network and try again")
    if len(choices) == 1:
        return next(iter(choices))
    for index, (ip, adapter) in enumerate(choices.items(), 1):
        print(f"{index}. {adapter} ({ip})")
    choice = int(input("Share on which trusted home network? Enter its number: "))
    if not 1 <= choice <= len(choices):
        raise ValueError("Invalid network selection")
    return list(choices)[choice - 1]


def authority(address, port):
    return address if port == 80 else f"{address}:{port}"


@contextmanager
def advertise(address, port):
    """Publish the HTTP service and its host A record for the server lifetime."""
    browser = None
    alias = None
    try:
        try:
            browser = Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
            service = ServiceInfo("_http._tcp.local.", "Dog Tracker._http._tcp.local.",
                                  addresses=[socket.inet_aton(address)], port=port, server=NAME + ".")
            browser.register_service(service, allow_name_change=False)
            alias = authority(NAME, port)
        except Exception as exc:
            # A duplicate service or blocked multicast must not prevent IP access.
            print(f"mDNS unavailable ({type(exc).__name__}). Use the numeric address.")
        yield alias
    finally:
        if browser:
            browser.close()


def welcome(host, alias):
    """Share only the public viewing URL. Open the numeric address locally."""
    link = "http://" + (alias or host)
    print(f"Guest viewing on trusted LAN: {link}\nDirect address: http://{host}")
    qr = qrcode.QRCode()
    qr.add_data(link)
    # ASCII works even in older Windows consoles. Spaces are the dark modules
    # on dark terminals, so print solid blocks for the light background.
    try:
        qr.print_ascii(invert=True)
    except UnicodeError:
        print("Console cannot display QR. Use the address above.")
    print("Keep the setup code private. Press Ctrl+C to stop.", flush=True)
    # Some desktop browser commands wait for their window to close.
    threading.Thread(target=_open_browser, args=(host,), daemon=True).start()


def _open_browser(host):
    try:
        webbrowser.open("http://" + host)
    except (OSError, webbrowser.Error):
        print("Open the direct address manually.")
