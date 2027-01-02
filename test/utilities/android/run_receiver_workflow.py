#!/usr/bin/env python3
"""Compatibility entry point for the shared android receiver scenario."""
if not __package__:
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    __package__ = "test.utilities.android"

from ..shared.receiver import load_parameters, main, receiver_matches, resolve


def resolve_parameters(parameters, device_override, receiver_override):
    return resolve("android", parameters, device_override, receiver_override)


if __name__ == "__main__":
    raise SystemExit(main("android"))
