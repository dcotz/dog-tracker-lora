"""Opt-in sharing on one private IPv4 interface. No wildcard or public bind."""
import socket
import subprocess
import sys
import threading
import webbrowser
from contextlib import ExitStack, contextmanager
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
def _bonjour(address, port):
    """Keep macOS's own responder authoritative for direct host queries."""
    interface = next(adapter.name for adapter in ifaddr.get_adapters()
                     if any(entry.ip == address for entry in adapter.ips))
    # Limit both the proxy A record and HTTP advertisement to the selected LAN.
    # dns-sd holds the registration until it exits. No system name is changed.
    process = subprocess.Popen([
        "/usr/bin/dns-sd", "-i", interface, "-P", "Dog Tracker", "_http._tcp",
        "local.", str(port), NAME + ".", address,
    ], stdin=subprocess.DEVNULL)
    try:
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            yield
        else:
            raise RuntimeError("Bonjour registration exited")
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@contextmanager
def advertise(address, port):
    """Publish the HTTP service and its host A record for the server lifetime."""
    with ExitStack() as resources:
        if sys.platform == "darwin":
            try:
                resources.enter_context(_bonjour(address, port))
            except (OSError, RuntimeError, StopIteration) as exc:
                print(f"Bonjour unavailable ({type(exc).__name__}). Trying zeroconf.")
            else:
                yield authority(NAME, port)
                return

        alias = None
        try:
            browser = Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
            resources.callback(browser.close)
            service = ServiceInfo("_http._tcp.local.", "Dog Tracker._http._tcp.local.",
                                  addresses=[socket.inet_aton(address)], port=port, server=NAME + ".")
            browser.register_service(service, allow_name_change=False)
            alias = authority(NAME, port)
        except Exception as exc:
            print(f"mDNS unavailable ({type(exc).__name__}). Use the numeric address.")
        yield alias


def welcome(host, alias):
    """Share only the public viewing URL. Open the numeric address locally."""
    # Phones can reach the server even when the network filters multicast.
    link = "http://" + host
    if alias:
        print(f"Bookmark: http://{alias}")
    print(f"Scan to open on this LAN: {link}")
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
