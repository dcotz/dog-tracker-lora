"""Reproduce consent-test setup in independent clean baselines without retrying a failure."""

import subprocess
import tempfile
import zipfile
from pathlib import Path

from audit import ROOT, exercise, require


def main():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "probe.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(path), sha,
                        "apps/android", "tests/fixtures"], cwd=ROOT, check=True)
        with zipfile.ZipFile(path) as archive:
            for index in range(1, 4):
                print(f"Consent probe {index}/3 at {sha}", flush=True)
                result = exercise(archive, ["RecoveryTest.failedRevocationPausesSharingAcrossReconnect"],
                                  None, 240, probe=index)
                require(result == "PASS", "Consent test failed")


if __name__ == "__main__":
    main()
