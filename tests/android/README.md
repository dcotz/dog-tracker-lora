# Android build and JVM checks

Use the [Android project instructions](../../apps/android/README.md#local-jvm-checks) to build locally. The [workflow](../../.github/workflows/android.yml) runs for each branch push tip, pull request opening or update, and manual dispatch. For an ad hoc run choose **Actions → Android debug and JVM tests → Run workflow** and select the branch. A PR can use a temporary merge SHA. Match the report to the commit you are reviewing.

The hosted Linux runner uses JDK 17, Android SDK 35, Build Tools 35.0.0 and the checked-in wrapper. It runs both Gradle tasks with `--continue` so independent tests can still report a failure if packaging breaks. No release signing settings or device credentials are provided. The hosted debug key is disposable. The job publishes reports only.

[report.py](report.py) is the CI reporting step. It checks the APK signature with apksigner and reads the packaged application ID, debug flag, minimum API and version with aapt. It combines Gradle's outcome with JUnit XML results. A failed build, invalid APK, missing test results, skips or failures fail the job. Download the Android artifact for Markdown and JSON summaries plus available XML and HTML reports. Retention is requested for 30 days. Early setup failures can leave only logs.

The [starter tests](../../apps/android/app/src/test/java/com/dcotz/dogtracking/DomainSmokeTest.kt) run production Kotlin on the host JVM. Keep framework-dependent tests and field evidence separate. Packaging for API 27 does not establish runtime compatibility, BLE recovery or locked-screen operation. See [field acceptance](../../apps/android/ACCEPTANCE.md).
