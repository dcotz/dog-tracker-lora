# Mobile device interface

[mobile_device.py](mobile_device.py) defines the Python `MobileDevice` protocol, shared target selection and manual command dispatch. [IOSDevice](../ios/device.py) uses Xcode and devicectl. [AndroidDevice](../android/device.py) uses Gradle and ADB. Each class implements installation, launch, status, connection, disconnection, navigation and closure directly. Run `python -m test.utilities.ios.device --help` or `python -m test.utilities.android.device --help` from the repository root. Each former standalone command is now a subcommand.

Use only the Python standard library. Run from the repository root with the platform tools installed as described in the linked platform guides. Device selection is explicit in the shared workflow. A missing requested ID fails even if another device is attached.

```python
from test.utilities.shared.mobile_device import MobileDevice

def inspect_receiver(device: MobileDevice) -> bool:
    return device.running() and device.connected(timeout=60)
```

Connection operations validate live identity and raise on missing evidence. Android checks Hiking Mode and may open Tracking for status verification. iOS requires the operator to check for an active hike. Use the existing [receiver scenario](receiver.py) and [run instructions](../../README.md) for the full sequence and cleanup. No setup file or private identifier belongs in this folder.
