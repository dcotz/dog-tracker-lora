"""USB serial discovery and connection."""

import os


def key(port):
    return os.path.normcase(os.path.realpath(port))


def discover():
    from serial.tools import list_ports

    return [(device.device, device.description) for device in sorted(list_ports.comports())]


def connect(port):
    from meshtastic.serial_interface import SerialInterface

    return SerialInterface(devPath=port)
