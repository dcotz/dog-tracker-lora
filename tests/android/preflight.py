"""Warm Gradle's dependency cache before tests. Never invoke a test task here."""

from pathlib import Path
import random
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
# Require the repository, HTTP operation and status on the same Gradle error line.
THROTTLED = re.compile(
    r"Could not (?:HEAD|GET) 'https://repo\.maven\.apache\.org/maven2/[^']+'.*Received status code 429\b"
)


def resolve(folder, run=subprocess.run, sleep=time.sleep, jitter=random.uniform):
    folder.mkdir(parents=True, exist_ok=True)
    command = ["./gradlew", "--console=plain", "--init-script", str(Path(__file__).with_suffix(".gradle")),
               ":app:resolveDebugTestClasspath"]
    for attempt in range(1, 4):
        path = folder / f"dependencies-{attempt}.log"
        with path.open("w", encoding="utf-8") as log:
            result = run(command, cwd=ROOT / "apps/android", stdout=log,
                         stderr=subprocess.STDOUT, timeout=180)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        print("\n".join(lines[-25:]), flush=True)
        if not result.returncode:
            return
        if attempt == 3 or not any(THROTTLED.search(line) for line in lines):
            raise subprocess.CalledProcessError(result.returncode, command)
        delay = 15 * 2 ** (attempt - 1) + jitter(0, 10)
        print(f"Maven Central HTTP 429 during setup. Waiting {delay:.1f}s before attempt {attempt + 1}.",
              flush=True)
        sleep(delay)


if __name__ == "__main__":
    resolve(ROOT / "test-reports" / sys.argv[1])
