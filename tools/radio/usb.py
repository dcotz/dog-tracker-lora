"""USB serial discovery and connection."""

import os


def key(port):
    # Resolve serial aliases for ownership checks. Keep the requested device
    # path unchanged when opening the SDK interface.
    return os.path.normcase(os.path.realpath(port))


def discover():
    """Enumerate local serial ports without opening or probing any device."""
    from serial.tools import list_ports

    return [(device.device, device.description) for device in sorted(list_ports.comports())]


def connect(port):
    from meshtastic.serial_interface import SerialInterface

    return SerialInterface(devPath=port)
