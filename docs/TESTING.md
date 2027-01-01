# Testing status and rebuild principles

**Status: planning, 1 January 2027.** The `testing_infrastructure` branch is a clean-start workstream for software tests, hardware-in-the-loop (HIL) and continuous integration (CI). Production application behaviour and release versions are retained from `main`. The previous testing files were removed intentionally; native mobile test targets and their test-only configuration have also been removed. Legacy verification scripts are not a supported runner.

Historical implementations and evidence remain available in the pre-reset [main checkpoint](https://github.com/dcotz/dog-tracker-lora/tree/989775bec191401df5a29d48ebb75f431b3e8b42) and closed PRs [85](https://github.com/dcotz/dog-tracker-lora/pull/85), [86](https://github.com/dcotz/dog-tracker-lora/pull/86) and [87](https://github.com/dcotz/dog-tracker-lora/pull/87). They do not constitute a passing result for this branch.

## Proposed structure

- Software verification: deterministic tests of actual production code and application behaviour without physical radios or devices where practical.
- Hardware acceptance: separately specified checks using real devices, radios and end-to-end operation. Run locally on demand, with explicit prerequisites and no AI dependency.
- CI: orchestration of the applicable software tests, not a second implementation of their logic. Decide triggers and coverage only after local execution is established.

Each new test needs a clear purpose, owner/component, prerequisites, inputs, steps, pass/fail criteria and evidence. It must be independently runnable. Missing prerequisites are not a pass. Do not weaken assertions to make a run green. Agree each phase with Davide before implementation.

Keep private, machine-specific test inputs under Git-ignored `test-inputs/` and reports under Git-ignored `test-reports/`, in appropriate subfolders. Date and number runs within each day; keep private device mappings and evidence out of Git. Do not scatter result files outside the repository or rely on temporary directories.

## During the reset

- Follow [production build instructions](BUILDS.md) for normal builds and launch the applications using their own guides.
- Preserve manual acceptance scenarios in [Android](../apps/android/ACCEPTANCE.md), [iOS](../apps/ios/README.md), [Mesh Toolkit](../apps/desktop/README.md) and the [web dashboard](../apps/web/README.md). These are not evidence that checks have been executed.
- No replacement automated suite or CI workflow has been approved or implemented yet. Do not infer a PASS from absent or skipped checks. Record actual observed evidence and remaining gaps. Main retains the previous implementation until Davide approves a verified replacement.
- No merges, device changes or live transmissions are authorised by this planning document.
