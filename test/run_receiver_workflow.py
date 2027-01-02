#!/usr/bin/env python3
"""Run the shared receiver scenario on a configured physical device."""
# Support both python -m test.run_receiver_workflow and direct script execution.
# Both routes use the same receiver phases as the platform test classes.
if __package__:
    from .utilities.shared.receiver import main
else:
    from utilities.shared.receiver import main

if __name__ == "__main__":
    raise SystemExit(main())
