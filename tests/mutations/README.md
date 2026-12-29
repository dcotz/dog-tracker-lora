# Test effectiveness audit

The [workflow](../../.github/workflows/effectiveness.yml) runs on branch pushes and manual dispatch. The ordinary regression workflow still checks pull request merges. Both have separate reports. For a local audit install the [dashboard test environment](../README.md#dashboard-integration) and run `python tests/mutations/audit.py` from the repository root with Git available.

The audit reads **committed HEAD**. Uncommitted fixes are excluded. It runs the full dashboard-enabled baseline, then applies each [case](cases.json) to a fresh temporary Git archive and reruns the affected component. Only the local disposable test service is started. No radios or external tiles are used. The original source stays untouched. Allow up to two concurrent test processes plus browser children.

Read `test-reports/audit.md` and `audit.json` or download the effectiveness artifact. Check its commit. A failed baseline stops the audit before scoring. A detected case requires an assertion failure with the same test inventory. A survivor passed the affected checks. An invalid case signals a stale replacement, execution error, missing test or timeout. Both survivors and invalid cases fail the workflow. Review failed assertion names and investigate unexpected results before accepting a detection. A passing panel only covers the listed changes.

Maintain each case against the behaviour in [shared scenarios](../SCENARIOS.md). Use one unique source replacement and the component that exercises it. Preserve initial survivor evidence when extending the suite. Never apply the deliberately broken variants to a production checkout.
