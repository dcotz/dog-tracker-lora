# Test effectiveness audit

See [unified verification](../README.md#unified-verification) for the fault checks, setup and combined evidence.

The [iOS audit](../ios/README.md#controlled-fault-audit) exercises eight Swift faults. The [Android audit](../android/README.md#controlled-fault-audit) uses a separate Kotlin panel and JVM reports.

The [workflow](../../.github/workflows/effectiveness.yml) runs on branch pushes and manual dispatch. The ordinary regression workflow still checks pull request merges. Both have separate reports. For a local audit install the [dashboard test environment](../README.md#dashboard-integration) and run `python tests/mutations/audit.py` from the repository root with Git available.

The audit reads **committed HEAD**. Uncommitted fixes are excluded. It runs the full dashboard-enabled baseline, then applies each [case](cases.json) to a fresh temporary Git archive and reruns the affected component. Only the local disposable test service is started. No radios or external tiles are used. If the clean baseline fails or skips, the audit records its assertion IDs in `audit.json` and stops before applying any faults. The original source stays untouched. Allow up to two concurrent test processes plus browser children.

Read `test-reports/audit.md` and `audit.json` or download the effectiveness artifact. Check its commit. A failed baseline stops the audit before scoring. A detected case requires an assertion failure in the named check with the same test inventory. Failing subtests count under their parent method. Failures confined to unrelated checks are invalid. A survivor passed the affected checks. An invalid case signals a stale replacement, execution error, missing test or timeout. Both survivors and invalid cases fail the workflow. Review failed assertion names and investigate unexpected results before accepting a detection. A passing panel only covers the listed changes.

Maintain each case against the behaviour in [shared scenarios](../SCENARIOS.md). Use one unique source replacement, the component that exercises it and the name of the intended test method. Preserve initial survivor evidence when extending the suite. Never apply the deliberately broken variants to a production checkout.

## Initial audit evidence

[Baseline run at 03e18de](https://github.com/dcotz/dog-tracker-lora/actions/runs/52514847738) used the original 52 passing checks. Eleven of 16 faults were detected. Five survived, so that audit correctly failed. Compare later reports against this same panel. The earlier exploratory run counted failing subtests incorrectly and is excluded.

| Survivor | Added regression |
|---|---|
| R3 | Interleave position and battery events, checking both clocks. |
| D3 | Check negative, zero and absent signal values in actual CSV rows. |
| S3 | Reject a queued point from before start or resume while allowing a point at the boundary. |
| S4 | Compare RX-only replacements with both the previous fix and radio receipt. |
| W2 | Show a four-minute-old fix as stale despite a recent radio receipt, then recover with a fresh fix. |
