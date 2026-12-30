# How Dog Tracker checks a change

1. **Test code** defines the inputs and expected results.
2. **Runners** execute the tests and write reports.
3. **GitHub Actions workflows** (YAML) decide when to run the jobs and coordinate their results.

## Orchestration

| Workflow | When it runs | What it checks |
| --- | --- | --- |
| [fast.yml](fast.yml) | Branch pushes, including main after merge | 23 [CI policy and reporting checks](../../tests/report_controls.py) on Linux, plus 41 lightweight Python tests when affected. |
| [verification.yml](verification.yml) | Mark a draft PR into main **Ready for review**, or run manually | Runs the 23 controls and selects ordinary suites for the proposed merge. Manual runs cover all 138 ordinary tests at the chosen ref, with optional audits. |

[ci_scope.py](../../scripts/verification/ci_scope.py) uses the complete base-to-proposed-merge diff for candidate selection. Shared dependencies can select several suites. Unknown paths select all three. [verify.py](../../scripts/verification/verify.py) checks the expected test inventories and combines reports. [tests/candidate.py](../../tests/candidate.py) checks that the verification receipt still matches the current PR head, base and merge tree.

## Ordinary tests

Each workflow runs when selected by verification or launched manually in Actions.

| Workflow | Full suite |
| --- | --- |
| [regression.yml](regression.yml) | 63 Python checks including the 41 lightweight tests and 22 dashboard checks |
| [android.yml](android.yml) | Debug APK build and 30 JVM tests |
| [ios.yml](ios.yml) | Simulator build and 45 XCTest methods |

## Fault audits · manual only

Run one directly in Actions or select **Include controlled fault audits** on a manual verification run. Each audit checks a clean baseline, then introduces deliberate faults in temporary copies to see whether tests detect them.

| Workflow | Fault scenarios |
| --- | --- |
| [effectiveness.yml](effectiveness.yml) | 16 Python |
| [android-audit.yml](android-audit.yml) | 9 Android |
| [ios-audit.yml](ios-audit.yml) | 8 iOS |

## Example · Android-only change

For an Android source change with no shared dependencies, a branch push runs just the 23 controls. **Ready for review** runs the controls and only the Android build and 30 tests. After merge, main runs lightweight sanity checks. No audits run automatically.

[Testing and reports](../../tests/README.md) · [Release checklist](../../docs/RELEASING.md)
