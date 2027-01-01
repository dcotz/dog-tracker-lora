# Component releases and rollback

## Source checkpoints

All four annotated tags below mark the same [merge of PR #41](https://github.com/dcotz/dog-tracker-lora/commit/ddfce01eb33a5fab469817670bb5b61c488c00ef) before consolidation. Each tag retrieves the entire repository. Its prefix identifies which component the version describes. They record source only. No signed binaries, store submissions or completed device acceptance are implied.

| Tag | Version authority | Launch and verification |
|---|---|---|
| [ios/v1.3.0](https://github.com/dcotz/dog-tracker-lora/tree/ios/v1.3.0) | [Xcode project](../apps/ios/DogTracking.xcodeproj/project.pbxproj) · build 40 | [Open DogTracking in Xcode](../apps/ios/README.md) and check on iPhone |
| [android/v0.1.0](https://github.com/dcotz/dog-tracker-lora/tree/android/v0.1.0) | [Gradle](../apps/android/app/build.gradle) · versionCode 1 | [Android Studio setup](../apps/android/README.md) and [API 27 acceptance](../apps/android/ACCEPTANCE.md) |
| [desktop/v1.9.1](https://github.com/dcotz/dog-tracker-lora/tree/desktop/v1.9.1) | [Desktop version](../apps/desktop/ui/desktop.py) | [Mesh Toolkit](../apps/desktop/README.md) · `python apps/desktop/mesh_toolkit.py` |
| [web/v0.2.0](https://github.com/dcotz/dog-tracker-lora/tree/web/v0.2.0) | [Browser](../apps/web/README.md) and [service](../backend/tracking_service/README.md) ship together | `python -m backend.tracking_service` for loopback, then check the LAN launcher separately |

The earlier `iphone-v1.0.0` tag remains unchanged. Never move an existing tag. The radio library is currently consumed from the checkout. Record its commit with the applications that use it.

## Preparing a change

1. Fetch current main. Record the base SHA. Create a dedicated `codex/` branch. Preserve local changes, recordings, keys and signing settings.
2. Identify affected components and read their setup, user guides and related specifications. For every code commit, include necessary documentation updates in that commit. If unchanged, note what was checked and why.
3. For each affected product use MAJOR.MINOR.PATCH from current main. Increment patch for compatible fixes, minor for new compatible capabilities and major for breaking changes. Reset lower components. Obtain Davide’s approval before implementing breaking changes. Apply the highest bump once for the change. Reconcile when main advances. Documentation alone needs no bump.
4. Keep iOS build numbers and Android version codes distinct for distributed builds. Keep signing credentials outside Git. Verify the signed artifact and identity before distribution. A successful debug build cannot confirm release signing.
5. Open a draft PR against `main`. Verify the exact candidate using the agreed checks when available and record the evidence. The [testing rebuild](TESTING.md) is in progress; the previous workflows and candidate receipt do not certify work on this branch. Check the actual entry point in a clean environment using the [component build guide](BUILDS.md). Record toolchain and dependency versions, check both Python consumers after shared radio changes, and use the component manual acceptance checklists. Report simulated checks, physical passes, failures and unrun cases separately. Do not merge the testing reset into `main` before the replacement strategy and its evidence have been reviewed by Davide.
6. Leave that PR unmerged for Davide’s review. Include the exact commit, version, launch steps, migration and rollback impact, documentation summary and known gaps. Include “Implementation assisted by OpenAI Codex” when applicable. Davide decides acceptance and merge.

## Recording a release

Verify the intended release revision against the agreed test specifications, and record any checks not yet available during the [testing rebuild](TESTING.md). Do not interpret absence of automated checks as a pass.

After merge and approval, verify the intended commit on main. Check the version in the tree and confirm the tag name is unused locally and remotely. Tag only the authorised commit. Push the exact tag ref and verify the peeled commit with `git ls-remote --tags origin`. Publishing a GitHub Release or distributing an artifact is a separate action.

Record component, tag, build, full SHA, changes, supported OS and firmware, dependency versions, data format changes, verified devices, skipped scenarios, limitations and rollback instructions. Redact logs, addresses, channel data and credentials.

## Inspecting an earlier version safely

From the repository root, substitute the desired component tag and an unused sibling directory.

```sh
git fetch origin --tags
git rev-parse "web/v0.2.0^{commit}"
git worktree add --detach ../dog-tracking-checkpoint web/v0.2.0
git -C ../dog-tracking-checkpoint rev-parse HEAD
```

For this baseline both hashes should equal `ddfce01eb33a5fab469817670bb5b61c488c00ef`. This leaves the current branch intact. Build using that checkout’s own instructions and a separate environment.

**Before operational rollback**, stop captures gracefully. Preserve the current binary where available and back up compatible data privately. Stop the web service before copying its data directory. Try the old service with a separate `--data-dir` first. Worktrees still share user settings and hardware. Keep a single owner per radio. Confirm stored data is readable before resuming writes.

A Git tag cannot restore radio configuration, mobile storage, signing credentials or installed dependencies. Mobile OS downgrade restrictions may require rebuilding approved older source with a new build identifier. Do not uninstall a live app or overwrite a database to force a downgrade. If compatibility is uncertain, retain the current installation and prepare a forward fix.
