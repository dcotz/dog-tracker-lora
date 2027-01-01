#!/usr/bin/env python3
"""Run the Android receiver connect command."""
if __package__:
    from .receiver import cli
else:
    from receiver import cli

if __name__ == "__main__":
    raise SystemExit(cli("connect"))
