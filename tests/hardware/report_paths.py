"""One private directory per hardware invocation, shared by its case reports."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import subprocess
import tempfile
from contextvars import ContextVar
from pathlib import Path
import re


_active = ContextVar("hardware_case", default=None)


def guard(root, name, path):
    """Require the root rule, no links and no tracked files in index or HEAD."""
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, timeout=8,
                                       stderr=subprocess.DEVNULL).decode().strip()
    try:
        relative = path.relative_to(root).as_posix()
        if (name not in ("test-inputs", "test-reports") or not relative.startswith(name + "/")
                or root.resolve() != root or path.resolve() != path
                or Path(git("rev-parse", "--show-toplevel")) != root
                or not re.fullmatch(r"\.gitignore:[0-9]+:/" + name + r"/\t.*",
                                    git("check-ignore", "-v", "--", relative))
                or git("ls-files", "--", name) or git("ls-tree", "HEAD", "--", name)):
            raise OSError("unsafe private directory")
    except (ValueError, RuntimeError, subprocess.SubprocessError):
        raise OSError("private Git exclusion unavailable") from None


def evidence():
    current = _active.get()
    if current is None:
        raise OSError("no numbered hardware case")
    run, case = current
    folder = run.case_folder(case) / "evidence"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.resolve() != folder:
        raise OSError("invalid evidence directory")
    return Path(tempfile.mkdtemp(prefix="ios-", dir=folder))


@dataclass(frozen=True)
class Run:
    folder: Path
    started: datetime

    @property
    def metadata(self):
        return dict(run=self.folder.name, started_local=self.started.isoformat(),
                    timezone=self.started.tzname(), started_utc=self.started.astimezone(timezone.utc).isoformat())

    def activate(self, case):
        _active.set((self, case))

    def case_folder(self, case):
        if not re.fullmatch(r"H0[1-8]", case):
            raise ValueError("Invalid hardware case")
        folder = self.folder / case
        if folder.resolve() != folder:
            raise OSError("invalid case directory")
        folder.mkdir(mode=0o700, exist_ok=True)
        return folder


def reserve(root, *, clock=lambda: datetime.now().astimezone()):
    started = clock()
    if started.utcoffset() is None:
        raise ValueError("Local time must have an offset")
    parent = root / "test-reports/hardware"
    guard(root, "test-reports", parent / "probe")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    prefix = started.date().isoformat() + "_run-"
    pattern = re.compile(prefix + r"([0-9]{3,})")
    # Never fill an old gap. mkdir arbitrates competing launches, even across processes.
    number = 1 + max((int(match[1]) for entry in parent.iterdir()
                      if (match := pattern.fullmatch(entry.name))), default=0)
    while True:
        path = parent / f"{prefix}{number:03d}"
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            number += 1
        else:
            return Run(path, started)

def save(folder, report, readable):
    """Write the machine-readable result last. Never truncate existing evidence."""
    if folder.resolve() != folder:
        raise OSError("invalid report directory")
    with (folder / "report.txt").open("x", encoding="utf8") as stream:
        stream.write(readable)
    with (folder / "report.json").open("x", encoding="utf8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
