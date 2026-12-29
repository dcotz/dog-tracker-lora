# Cross-component verification

Use the [shared scenarios and evidence record](SCENARIOS.md) across applications. The checks below cover dashboard-specific behaviour.

## Web dashboard 0.2.0 guest access

**Checks so far** · On macOS the dashboard responded through its LAN IP and hostname. A temporary Bonjour name also worked after 125 seconds. The numeric QR payload was checked separately. Some clients have reported intermittent hostname failures despite working IP access. Cross-device reliability remains unconfirmed.

**Manual checks** · On Windows and macOS launch from the repository root with the documented shortcuts. Scan the QR on another device and verify the numeric HTTP address. On that device try both `http://dogtracker.local:8000` and `http://dogtracker.local.:8000`. Record each result separately. Close the phone browser and reopen the bookmark after at least three minutes without browsing for services. Stop with Ctrl+C and check that the Mac’s dashboard Bonjour helper exits. Restart after an address change and try the bookmark again. Verify guest viewing, blocked edits and sending, unlocked edits, relocking, and token-restricted launch separately. These LAN checks require a real private network.

## Web dashboard 0.1.0

This checklist records the scope of [PR #40](https://github.com/dcotz/dog-tracker-lora/pull/40). It is a manual acceptance guide. No automated test suite runs from this directory.

### Checked in development

- The Linux Python launcher and Chromium sessions at desktop and mobile widths exercised shared profiles, live marker updates and SQLite persistence.
- Simulated packets and receiver sessions exercised stale or invalid readings, zero values, channel submission, link loss and retry, receiver switching and local cache sampling. SDK submission cannot confirm over-the-air delivery.
- Temporary databases covered receiver password setup, locking, reset and retention. Simulated map tiles covered layer switching and fallback. Sample positions covered manual placement, two-node distance, independent route controls, trimming, pause segments and restoration after restart.

### Physical acceptance still to record

1. Follow [host setup](../backend/tracking_service/README.md) on Windows and macOS. Check SARN Wi-Fi discovery and manual addressing, then test USB and BLE separately. Use one client per receiver.
2. Run the [browser field check](../apps/web/README.md#field-check) with a real phone or tablet on the LAN, two consenting test trackers, live imagery and a second radio to confirm delivery. Check powered and battery readings, quiet periods and receiver recovery. Compare the latest marker with a stopped track.
3. Stop the service and run the [Mesh Toolkit smoke checklist](../apps/desktop/README.md#smoke-checklist) with the same hardware. Check node download, simultaneous Monitor and Log, Telemetry, channel messaging and clean reconnect. Verify CSV playback separately.

Record the commit, host OS, receiver firmware, transport and observed result for each run. Keep credentials, private messages and real location traces out of Git. A merged change or simulated check does not establish hardware acceptance.
