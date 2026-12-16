"""BLE addresses include platform-specific identifiers such as macOS UUIDs."""


def key(address):
    # Normalise only the comparison key. Pass the original platform identifier
    # back to the SDK, including CoreBluetooth UUIDs on macOS.
    return address.casefold()


def discover():
    """Return advertised Meshtastic addresses paired with display names."""
    from meshtastic.ble_interface import BLEInterface

    return sorted((device.address, device.name or "Unnamed") for device in BLEInterface.scan())


def connect(address):
    from meshtastic.ble_interface import BLEInterface

    return BLEInterface(address=address)
