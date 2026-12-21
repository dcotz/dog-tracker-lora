"""Local Meshtastic TCP adapter. Connection DNS and TCP work run only in the SDK worker."""

import ipaddress
import re
import socket
import time
from queue import Empty, Queue
from contextlib import suppress

DEFAULT_PORT = 4403
# Firmware PhoneAPI.h SPECIAL_NONCE_ONLY_NODES. Unlike a full config request,
# this keeps the SDK's current channel list and connection identity intact.
NODES_ONLY_ID = 69421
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


def discover(report=None):
    """Browse local Meshtastic advertisements for five seconds, returning (host, port, label)."""
    from zeroconf import IPVersion, ServiceBrowser, ServiceStateChange, Zeroconf

    service = "_meshtastic._tcp.local."
    events = Queue()
    devices = {}
    announcements = 0

    def log(message):
        if report is not None:
            report(message)

    def changed(zeroconf, service_type, name, state_change):
        # Resolve outside the browser callback so other announcements can arrive.
        events.put((name, state_change))

    log(f"Opening IPv4 mDNS browser for {service}")
    with Zeroconf(ip_version=IPVersion.V4Only) as network:
        browser = ServiceBrowser(network, service, handlers=[changed])
        try:
            log("Listening for local announcements for 5 seconds…")
            deadline = time.monotonic() + 5
            while (remaining := deadline - time.monotonic()) > 0:
                try:
                    name, state = events.get(timeout=remaining)
                except Empty:
                    break
                # Service instance names are untrusted LAN input. Keep output single-line.
                instance = "".join(c for c in name.removesuffix("." + service)
                                   if c.isprintable())[:80] or "Unnamed"
                if state == ServiceStateChange.Removed:
                    log(f"Withdrawn: {instance}")
                    devices.pop(name, None)
                    continue
                announcements += 1
                log(f"Resolving {instance}…")
                timeout = min(800, int((deadline - time.monotonic()) * 1000))
                if timeout <= 0:
                    log("Discovery window ended before resolution.")
                    break
                info = network.get_service_info(service, name, timeout=timeout)
                if info is None:
                    log(f"{instance}: no service details within {timeout} ms")
                    continue
                if not info.port:
                    log(f"{instance}: missing TCP port")
                    continue
                parts = [info.properties.get(key) for key in (b"shortname", b"id")]
                label = " - ".join(part.decode("utf-8", "replace") for part in parts if part)
                label = label or name.removesuffix("." + service)
                label = "".join(c for c in label if c.isprintable())[:80] or "Meshtastic"
                # Treat all advertised data as untrusted, just like manual input.
                devices[name] = [(ip, info.port, label) for ip in info.parsed_addresses()
                                 if any(ipaddress.IPv4Address(ip) in lan for lan in LAN_NETWORKS)]
                if not devices[name]:
                    log(f"{instance}: no eligible private or link-local IPv4 address")
                for ip, port, display in devices[name]:
                    log(f"Advertised: {display} — {ip}:{port}")
        finally:
            browser.cancel()
    unique = {(ip, port): label for entries in devices.values() for ip, port, label in entries}
    log(f"Complete • announcements/updates: {announcements} • unique endpoints: {len(unique)}")
    if not unique:
        log("Check LAN and multicast access or enter the radio IP manually.")
    return sorted(((ip, port, label) for (ip, port), label in unique.items()),
                  key=lambda row: (row[2].casefold(), row[0], row[1]))


class SetupTrace:
    """Summarise the SDK reader during setup without retaining payloads or keys."""

    def __init__(self, report):
        self.report = report
        self.active = True
        self.frames = self.handled = self.nodes = self.channels = 0
        self.last = None
        self.kind = "none"
        self.completion = "not seen"

    def frame(self, data, expected):
        from meshtastic.protobuf import mesh_pb2

        self.frames += 1
        self.last = time.monotonic()
        # SDK field names are safe to display. Never stringify a whole message.
        message = mesh_pb2.FromRadio()
        message.ParseFromString(data)
        self.kind = next((field.name for field, _ in message.ListFields()
                          if field.containing_oneof is not None), "unknown")
        if self.kind in ("config", "moduleConfig", "module_config"):
            section = getattr(message, self.kind)
            names = ", ".join(field.name for field, _ in section.ListFields())
            self.report(f"{self.kind} section: {names or 'empty'}")
        elif self.kind == "channel":
            self.channels += 1
            self.report(f"Channel slot {message.channel.index} received")
        elif self.kind == "node_info":
            self.nodes += 1
            if self.nodes == 1 or self.nodes % 25 == 0:
                self.report(f"Node records received: {self.nodes}")
        elif self.kind == "config_complete_id":
            self.completion = "matched" if message.config_complete_id == expected else "mismatch"
            self.report(f"Configuration completion ID: {self.completion}")
        elif self.kind == "rebooted":
            self.report("Receiver reported reboot")

    def snapshot(self):
        last = self.last
        age = "none" if last is None else f"{self.kind} {time.monotonic() - last:.1f}s ago"
        return (f"Frames={self.frames} • SDK returned={self.handled} • last={age} • "
                f"channels={self.channels} • node records={self.nodes} • completion={self.completion}")


def connect(target, *, trace=None, skip_nodes=False):
    """Open one SDK session to the validated IPv4 destination. Never retry invisibly."""
    from meshtastic.tcp_interface import TCPInterface

    if trace:
        from importlib.metadata import PackageNotFoundError, version

        with suppress(PackageNotFoundError):
            trace.report(f"Meshtastic Python SDK {version('meshtastic')}")
    host, port = target.rsplit(":", 1)
    # Resolve once and pass the checked numeric address to the SDK. A second
    # lookup must not be able to redirect the connection to a public address.
    address = ipaddress.IPv4Address(socket.gethostbyname(host))
    require_local(address)

    class LocalTCPInterface(TCPInterface):
        # SDK 2.7 calls myConnect both at startup and on socket EOF. A new
        # handshake must start a new user-visible session and CSV interval.
        opened = False

        node_events = None

        def request_nodes(self, events):
            """Request a directory refresh without resetting the SDK connection."""
            from meshtastic.protobuf import mesh_pb2

            self.node_events = events
            self._sendToRadio(mesh_pb2.ToRadio(want_config_id=NODES_ONLY_ID))

        def _handleFromRadio(self, fromRadioBytes):
            if self.node_events is not None:
                from meshtastic.protobuf import mesh_pb2

                frame = mesh_pb2.FromRadio.FromString(bytes(fromRadioBytes))
                if frame.config_complete_id == NODES_ONLY_ID:
                    # This completion belongs to our request, not the SDK handshake.
                    events, self.node_events = self.node_events, None
                    events.put(("nodes_complete", None))
                    return
                if frame.HasField("my_info") or frame.HasField("rebooted"):
                    # Older firmware can treat the nonce as a full reconfiguration.
                    self.node_events.put(("error", "Unexpected full setup during node download"))
                    self.node_events = None
                elif frame.HasField("node_info"):
                    # Retain only directory metadata. Cached fixes are not live traffic.
                    node = frame.node_info
                    self.node_events.put(("directory_node", (node.num, node.user.short_name)))
            # Observe the same framed bytes the SDK receives. Forward exactly once,
            # even if a future protobuf layout defeats the diagnostic parser.
            if trace is None or not trace.active:
                return super()._handleFromRadio(fromRadioBytes)
            try:
                trace.frame(fromRadioBytes, getattr(self, "configId", None))
            except Exception as exc:
                trace.kind = "unclassified"
                trace.report(f"Frame inspection failed ({type(exc).__name__})")
            try:
                result = super()._handleFromRadio(fromRadioBytes)
            except Exception as exc:
                trace.report(f"SDK handler failed on {trace.kind} ({type(exc).__name__})")
                raise
            trace.handled += 1
            return result

        def myConnect(self):
            if self.opened:
                if trace and trace.active:
                    trace.report("SDK attempted TCP reconnect during setup")
                raise ConnectionError("Wi-Fi receiver disconnected")
            self.opened = True
            link = socket.create_connection((self.hostname, self.portNumber), timeout=10)
            # The SDK's reader expects blocking reads. A quiet mesh is healthy.
            link.settimeout(None)
            self.socket = link
            if trace and trace.active:
                trace.report("TCP connected • waiting for Meshtastic frames")
            with suppress(OSError):
                link.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                if hasattr(socket, "SIO_KEEPALIVE_VALS"):
                    link.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 30000, 10000))
                else:
                    for name, seconds in (("TCP_KEEPIDLE", 30), ("TCP_KEEPALIVE", 30),
                                          ("TCP_KEEPINTVL", 10), ("TCP_KEEPCNT", 3)):
                        if hasattr(socket, name):
                            link.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), seconds)

    # The SDK chooses the config-only nonce for noNodes. Still require the
    # matching completion frame and normal channel setup before accepting traffic.
    return LocalTCPInterface(hostname=str(address), portNumber=int(port), noNodes=skip_nodes)


def connected(radio):
    """Detect the SDK dropping its socket before its connection flag clears."""
    link = radio.socket
    return link is not None and link.fileno() >= 0
