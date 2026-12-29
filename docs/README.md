# Engineering documentation

## Engineering references

- [Architecture and ownership](ARCHITECTURE.md)
- [Tracking behaviour and open decisions](TRACKING_BEHAVIOUR.md)
- [Source checkpoints, releases and rollback](RELEASING.md)
- [Automated checks and local launchers](../tests/README.md)
- [Verification scenarios](../tests/SCENARIOS.md)

## Python tools

- [Tracking service](../backend/tracking_service/README.md) runs the [web dashboard](../apps/web/README.md) without Qt. Use its own requirements and launch locally from the repository root with `python -m backend.tracking_service`. For phone access use the [LAN launchers](../backend/tracking_service/README.md#trusted-lan-access).
- [Mesh Toolkit](../apps/desktop/README.md) contains the desktop launcher, logger, viewer, Monitor, Messages, Map, Telemetry, Radio controls and their shared UI components. See the [Mesh Toolkit user guide](../apps/desktop/USER_GUIDE.md) or [setup and standalone commands](../apps/desktop/README.md#first-launch).
- [Radio](../libraries/radio/README.md) provides reusable USB, Bluetooth LE and local Wi-Fi discovery and TCP sessions for Python applications. It has its own dependencies and no GUI requirement.

## Desktop launch

Use the [Python 3.12 build guide](BUILDS.md) for Mesh Toolkit. The root requirements file retains flexible ranges. For the dashboard use the [separate web environment](../backend/tracking_service/README.md#first-launch). Avoid connecting both applications to the same receiver.

From the repository root with your desktop virtual environment active, run

```sh
python -m pip install -r apps/desktop/requirements-py312.txt
python "apps/desktop/mesh_toolkit.py"
```

New recordings go to `apps/desktop/position_logger/data/`. Existing recordings stay in `tools/Position App/position_logger/data/` or `tools/position_logger/data/`. All three directories are ignored by Git. Use **Review → Open CSV** to open older files directly.

See [migration steps](MIGRATION.md) for old and new paths.

[Earlier Python guide history](https://github.com/dcotz/dog-tracker-lora/commits/11e54e618e38b1d0a476ec7eac54a0c2c4ca1476/tools/README.md)
