"""Local Meshtastic TCP adapter. DNS and socket work run only in the SDK worker."""

import ipaddress
import re
import socket
from contextlib import suppress

DEFAULT_PORT = 4403
LAN_NETWORKS = tuple(ipaddress.ip_network(prefix) for prefix in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
))


class LocalAddressError(ValueError):
    """Reject non-LAN destinations before opening a TCP socket."""


def endpoint(host, port=DEFAULT_PORT):
    """Return a stable host:port key without blocking the caller on DNS."""
    host = host.strip().lower().removesuffix(".")
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("Choose a TCP port from 1 to 65535.")
    if re.fullmatch(r"[0-9.]+", host):
        try:
            address = ipaddress.IPv4Address(host)
        except ValueError as exc:
            raise ValueError("Enter a valid local IPv4 address.") from exc
        require_local(address)
    elif len(host) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in host.split(".")
    ):
        raise ValueError("Enter a LAN hostname or private IPv4 address without a URL or port.")
    return f"{host}:{port}"


def require_local(address):
    if not any(address in network for network in LAN_NETWORKS):
        raise LocalAddressError("Use a private or link-local IPv4 receiver on your LAN.")


def connect(target):
    """Open one SDK session to the validated IPv4 destination. Never retry invisibly."""
    from meshtastic.tcp_interface import TCPInterface

    host, port = target.rsplit(":", 1)
    # Resolve once and pass the checked numeric address to the SDK. A second
    # lookup must not be able to redirect the connection to a public address.
    address = ipaddress.IPv4Address(socket.gethostbyname(host))
    require_local(address)

    class LocalTCPInterface(TCPInterface):
        # SDK 2.7 calls myConnect both at startup and on socket EOF. A new
        # handshake must start a new user-visible session and CSV interval.
        opened = False

        def myConnect(self):
            if self.opened:
                raise ConnectionError("Wi-Fi receiver disconnected")
            self.opened = True
            link = socket.create_connection((self.hostname, self.portNumber), timeout=10)
            # The SDK's reader expects blocking reads. A quiet mesh is healthy.
            link.settimeout(None)
            self.socket = link
            with suppress(OSError):
                link.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                if hasattr(socket, "SIO_KEEPALIVE_VALS"):
                    link.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 30000, 10000))
                else:
                    for name, seconds in (("TCP_KEEPIDLE", 30), ("TCP_KEEPALIVE", 30),
                                          ("TCP_KEEPINTVL", 10), ("TCP_KEEPCNT", 3)):
                        if hasattr(socket, name):
                            link.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), seconds)

    return LocalTCPInterface(hostname=str(address), portNumber=int(port))


def connected(radio):
    """Detect the SDK dropping its socket before its connection flag clears."""
    link = radio.socket
    return link is not None and link.fileno() >= 0
