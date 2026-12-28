# Updating an existing checkout

The desktop Position App is now **Mesh Toolkit**. If you tried the earlier layout, replace `apps/desktop/position_app.py` with `apps/desktop/mesh_toolkit.py`. Existing preferences still use the same internal settings key.

Update shortcuts, VS Code launch configurations and Xcode recent projects to the new locations. Run commands from the repository root. Keep your existing virtual environment if compatible. To refresh dependencies, use the [desktop install command](README.md). The app settings, keyring identifiers, iOS bundle identifier and signing configuration are unchanged.

| Purpose | Previous path | Current path |
|---|---|---|
| iPhone | `AppleApp/DogTracking/DogTracking.xcodeproj` | [apps/ios/DogTracking.xcodeproj](../apps/ios/DogTracking.xcodeproj) |
| Desktop | `tools/Position App/position_app.py` | [apps/desktop/mesh_toolkit.py](../apps/desktop/mesh_toolkit.py) |
| CLI | `tools/Position App/position_logger/position_logger.py` | [apps/desktop/position_logger/position_logger.py](../apps/desktop/position_logger/position_logger.py) |
| Logger window | `tools/Position App/position_logger/position_logger_hmi.py` | [apps/desktop/position_logger/position_logger_hmi.py](../apps/desktop/position_logger/position_logger_hmi.py) |
| Viewer | `tools/Position App/position_viewer/position_viewer.py` | [apps/desktop/position_viewer/position_viewer.py](../apps/desktop/position_viewer/position_viewer.py) |
| Desktop dependencies | `tools/Position App/requirements.txt` | [apps/desktop/requirements.txt](../apps/desktop/requirements.txt) |
| Radio library | `tools/radio/` | [libraries/radio/](../libraries/radio/README.md) |
| Python tools index | `tools/README.md` | [docs/README.md](README.md) |

On macOS run `open apps/ios/DogTracking.xcodeproj` and follow the [signing guide](../apps/ios/README.md#sign-and-run). If Xcode stored your team locally, select it again. Close old project windows before switching paths.

For a separate Python consumer replace the old `tools/` import root with `libraries/` and install `libraries/radio/requirements.txt`. Imports such as `from radio.manager import RadioManager` stay the same. The desktop launchers handle this automatically. Repository hooks and `scripts/setup-git.sh` stay in place.

The web dashboard has its [own setup](../backend/tracking_service/README.md#first-launch). Launch it from main with `python -m backend.tracking_service` in the web environment. Keep the same host account and data directory when updating. The service uses SQLite and does not import, move or overwrite desktop CSV recordings.

Old directories may remain on disk because they contain ignored data. Keep them until you have checked and backed up your recordings and other local files.
