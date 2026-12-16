"""BLE addresses include platform-specific identifiers such as macOS UUIDs."""


def key(address):
    return address.casefold()


def discover():
    from meshtastic.ble_interface import BLEInterface

    return sorted((device.address, device.name or "Unnamed") for device in BLEInterface.scan())


def connect(address):
    from meshtastic.ble_interface import BLEInterface

    return BLEInterface(address=address)
