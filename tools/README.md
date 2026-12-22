# Tools

- [Position App](Position%20App/README.md) contains the desktop launcher, logger, viewer, Monitor, Messages, Map, Telemetry, Radio controls and their shared UI components. See the [Position App user guide](Position%20App/USER_GUIDE.md) or [setup and standalone commands](Position%20App/README.md#first-launch).
- [Radio](radio/README.md) provides reusable USB, Bluetooth LE and local Wi-Fi discovery and TCP sessions for Python applications. It has its own dependencies and no GUI requirement.

From the repository root with your virtual environment active, run

```sh
python -m pip install -r requirements.txt
python "tools/Position App/position_app.py"
```

New recordings go to `tools/Position App/position_logger/data/`. Existing recordings stay in `tools/position_logger/data/`. Both directories are ignored by Git. Use **Review → Open CSV** to open older files directly.
