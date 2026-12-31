"""Resolve private HIL inputs without trusting a path merely because it exists."""
import os
from pathlib import Path
import stat

import preflight as h


def base():
    return h.ROOT / "test-inputs" / "hardware"


def ignored(path):
    try:
        from report_paths import guard
        guard(h.ROOT, "test-inputs", path)
    except OSError:
        raise h.Missing("cannot verify private Git exclusion") from None


def directory():
    """Create only owned, private directories under a verified repository root."""
    ignored(base() / "probe")
    for folder in (base().parent, base()):
        folder.mkdir(mode=0o700, exist_ok=True)
        info = folder.lstat()
        h.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                  and not info.st_mode & 0o077, "require private owned test-inputs and hardware directories")
    return base()


def input_path(source):
    path = Path(source).expanduser().absolute()
    try:
        resolved = path.resolve()
    except RuntimeError:
        raise h.Missing("invalid private file link") from None
    if path.is_relative_to(h.ROOT) or resolved.is_relative_to(h.ROOT):
        h.require(path == resolved and resolved.is_relative_to(base()), "unsafe local input path")
        ignored(path)
        for parent in path.parents:
            if parent == h.ROOT:
                break
            info = parent.lstat()
            mask = 0o077 if parent in (base(), base().parent) else 0o022
            h.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                      and not info.st_mode & mask, "unsafe local input directory")
        info = path.lstat()
        h.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                  and info.st_nlink == 1 and not info.st_mode & 0o077, "require private owned input file")
    return resolved


def config(explicit=None):
    if explicit is not None:
        return input_path(explicit)
    local = base() / "h01.json"
    if os.path.lexists(local):
        return input_path(local)
    return Path.home() / ".dog-tracking" / "h01.json"


def configure(parser, args):
    try:
        args.config = config(args.config)
    except (OSError, RuntimeError, h.Missing):
        parser.error("unsafe local configuration; check Git exclusion, ownership and permissions")


def work():
    folder = directory() / "work"
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    h.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
              and not info.st_mode & 0o077, "unsafe private work directory")
    return folder
