"""Measure a fixed panel of behavioural faults against tests in the committed tree."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "test-reports"
RUNNER = "scripts/verification/run_tests.py"
SOURCES = ("apps/desktop", "apps/web", "backend", "libraries/radio", "tests", RUNNER)


def execute(folder, component):
    """Use the ordinary entry point in a new interpreter for every variant."""
    result = subprocess.run(
        [sys.executable, RUNNER, "--dashboard", "--component", component],
        cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=150,
        encoding="utf-8", errors="replace",
    )
    report = folder / "test-reports/report.json"
    if result.returncode not in (0, 1) or not report.is_file():
        raise RuntimeError(f"Runner failed ({result.returncode}): {result.stdout[-600:]}")
    data = json.loads(report.read_text(encoding="utf-8"))
    if (result.returncode == 0) != (data["result"] == "PASS"):
        raise RuntimeError("Runner result disagrees with exit code")
    return data["components"]


def trial(case, archive, baseline):
    row = {key: case[key] for key in ("id", "component", "description")}
    row.update(status="invalid", tests=[], detail="")
    try:
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            with zipfile.ZipFile(archive) as source:
                source.extractall(folder)
            path = (folder / case["path"]).resolve()
            if not path.is_relative_to(folder) or path.suffix not in (".py", ".js"):
                raise ValueError("Invalid source location")
            text = path.read_text(encoding="utf-8")
            if text.count(case["before"]) != 1 or case["before"] == case["after"]:
                raise ValueError("Expected exactly one distinct source replacement")
            modified = text.replace(case["before"], case["after"])
            if path.suffix == ".py":
                compile(modified, case["path"], "exec")
            path.write_text(modified, encoding="utf-8")
            component = case["component"]
            result = execute(folder, component)[component]
            failures = result["failures"]
            row["tests"] = [name for name, _ in failures]
            # A missing test, import error or crash is not evidence of detection.
            # unittest reports each failing subTest separately, while the
            # baseline records one success under its parent method.
            failed_methods = {name.split(" ", 1)[0] for name in row["tests"]}
            inventory = sorted(result["passed"] + list(failed_methods))
            if result["skipped"] or inventory != sorted(baseline[component]["passed"]):
                raise ValueError("Test inventory changed or checks were skipped")
            for name, trace in failures:
                if not any(line.startswith("AssertionError") for line in trace.splitlines()):
                    raise ValueError(f"{name}: {trace[-300:]}")
            if failures and not any(name.endswith("." + case["check"]) for name in failed_methods):
                raise ValueError("Only unrelated assertions failed")
            row["status"] = "detected" if failures else "survived"
    except Exception as exc:
        row["detail"] = str(exc)
    print(row["id"], row["status"], row["detail"], *row["tests"], flush=True)
    return row


def publish(sha, count, rows):
    counts = {key: sum(row["status"] == key for row in rows)
              for key in ("detected", "survived", "invalid")}
    lines = ["# Test effectiveness audit", "", f"Commit `{sha}` · {count} baseline checks passed", "",
             " · ".join(f"{key}: {value}" for key, value in counts.items()), "",
             "| ID | Deliberate fault | Result | Failing checks |", "|---|---|---|---|"]
    for row in rows:
        names = ", ".join(sorted({name.split(" ", 1)[0].rsplit(".", 1)[-1] for name in row["tests"]}))
        lines.append(f"| {row['id']} | {row['description']} | {row['status']} | {names or '—'} |")
    lines.extend(["", "Each fault runs independently against its component. See JSON for invalid cases.",
                  "This panel does not measure overall defect coverage or physical behaviour."])
    REPORTS.mkdir(exist_ok=True)
    report = dict(commit=sha, baseline=count, counts=counts, cases=rows)
    (REPORTS / "audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (REPORTS / "audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return int(counts["detected"] != len(rows))


def main():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory() as work:
        archive = Path(work) / "source.zip"
        # Exclude untracked data, credentials, local edits, bytecode and old reports.
        subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), sha, *SOURCES],
                       cwd=ROOT, check=True)
        clean = Path(work) / "baseline"
        with zipfile.ZipFile(archive) as source:
            source.extractall(clean)
        cases = json.loads((clean / "tests/mutations/cases.json").read_text(encoding="utf-8"))
        if not cases or len({case["id"] for case in cases}) != len(cases):
            raise ValueError("Expected a nonempty panel with unique IDs")
        baseline = execute(clean, "all")
        if any(group["failures"] or group["skipped"] for group in baseline.values()):
            # The clean archive disappears on exit. Retain its assertion IDs separately
            # from deliberate faults, without publishing arbitrary traceback text.
            names = [name for group in baseline.values() for name in group["assertions"]]
            REPORTS.mkdir(exist_ok=True)
            failed = dict(commit=sha, baseline=0, baseline_assertions=names, cases=[])
            (REPORTS / "audit.json").write_text(json.dumps(failed, indent=2), encoding="utf-8")
            (REPORTS / "audit.md").write_text(
                f"# Baseline incomplete at {sha}\n\n{len(names)} assertion failures. No mutations run.\n",
                encoding="utf-8")
            raise RuntimeError(f"Baseline failed or skipped checks. Run python {RUNNER} --all --dashboard")
        count = sum(len(group["passed"]) for group in baseline.values())
        print(f"Baseline passed: {count}", flush=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda case: trial(case, archive, baseline), cases))
        return publish(sha, count, rows)


if __name__ == "__main__":
    sys.exit(main())
