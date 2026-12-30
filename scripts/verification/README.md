# Verification scripts

Use the [test guide](../../tests/README.md) for prerequisites, reports and manual audit options. Run commands from the repository root.

| Entry point | Purpose |
| --- | --- |
| [run_tests.py](run_tests.py) | Run the Python checks. Start with `python3 scripts/verification/run_tests.py --all` or double-click **Run Tests** on Windows or macOS. Add `--dashboard` after installing the browser dependencies. |
| [verify.py](verify.py) | Run suites and validate their evidence. `python3 scripts/verification/verify.py python` includes dashboard integration. **Verify All.command** and **Verify Windows.bat** also request fault audits. |
| [ci_scope.py](ci_scope.py) | Select suites from GitHub event data and the Git diff. Changes here or to either runner select all ordinary suites for candidate verification. |

Reports stay under `test-reports/` at the repository root. [Candidate verification](../../tests/candidate.py) uses the same selection rules and inventory checks. [Hardware preflight](../../tests/hardware/README.md) runs separately.
