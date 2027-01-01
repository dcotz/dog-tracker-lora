#!/usr/bin/env python3
"""Run the shared receiver scenario on a configured physical device."""
if __package__:
    from .utilities.shared.receiver import main
else:
    from utilities.shared.receiver import main

if __name__ == "__main__":
    raise SystemExit(main())
