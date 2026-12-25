"""BLE addresses include platform-specific identifiers such as macOS UUIDs."""

from .node_download import NodeDownloadMixin


def key(address):
    # Normalise only the comparison key. Pass the original platform identifier
    # back to the SDK, including CoreBluetooth UUIDs on macOS.
    return address.casefold()


def discover():
    """Return advertised Meshtastic addresses paired with display names."""
    from meshtastic.ble_interface import BLEInterface

    return sorted((device.address, device.name or "Unnamed") for device in BLEInterface.scan())


def connect(address, *, skip_nodes=False):
    from meshtastic.ble_interface import BLEInterface

    class BluetoothReceiver(NodeDownloadMixin, BLEInterface):
        """Keep directory downloads on this receiver's existing connection."""

    return BluetoothReceiver(address=address, noNodes=skip_nodes)
