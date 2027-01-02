#!/usr/bin/env python3
"""Compatibility command. Implementation lives in device.py."""
if __name__ == "__main__":
    if not __package__:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
        __package__ = "test.utilities.android"
    from .device import cli
    raise SystemExit(cli("build_install"))
