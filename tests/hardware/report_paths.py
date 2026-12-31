"""One private directory per hardware invocation, shared by its case reports."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re


@dataclass(frozen=True)
class Run:
    folder: Path
    started: datetime

    @property
    def metadata(self):
        return dict(run=self.folder.name, started_local=self.started.isoformat(),
                    timezone=self.started.tzname(), started_utc=self.started.astimezone(timezone.utc).isoformat())

    def case_folder(self, case):
        if not re.fullmatch(r"H0[1-8]", case):
            raise ValueError("Invalid hardware case")
        folder = self.folder / case
        folder.mkdir(mode=0o700)
        return folder


def reserve(root, *, clock=lambda: datetime.now().astimezone()):
    started = clock()
    if started.utcoffset() is None:
        raise ValueError("Local time must have an offset")
    parent = root / "test-reports/hardware"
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
    with (folder / "report.txt").open("x", encoding="utf8") as stream:
        stream.write(readable)
    with (folder / "report.json").open("x", encoding="utf8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
