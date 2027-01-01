#!/usr/bin/env python3
"""Run the Android receiver connect command."""
if __package__:
    from .receiver import choose_receiver, cli
else:
    from receiver import choose_receiver, cli

if __name__ == "__main__":
    raise SystemExit(cli("connect"))
