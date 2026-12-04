"""The release identifier: one short ID for every file a release can change.

A commit is not enough. A prompt or a tool description edited on disk, with nothing
committed, changes how the agent behaves, so it has to show as a new release. The ID
is a hash of the content of every file in RELEASE_PATHS as they are on disk now,
never of git's state. It goes on every run record (and so on its `run_start` trace
line) and on every span.

    current()   -> "r-3f9a1c0b7d2e"   the ID of the tree as it is on disk
    loaded()    -> "r-3f9a1c0b7d2e"   the ID this process first saw: what is running, for traces and spans
    manifest()  -> {path: sha256}     what went into it, to see which file changed
    changed(a, b)                     the files that differ between two manifests

What is in a release: the agent, the app and its templates, the channel, the policy
file and hook, the sandbox, the harness, the run command, and the three config files
and the requirements. What is not: the golden set and its checks (tasks/, checks/,
eval/) and the tests, because they measure a release and do not change it; the records
(results/, traces/, state/); and the write-ups (docs/, decisions/, experiments/, ops/,
README.md, ARCHITECTURE.md, CHANGES.md). That is the same split as records.NOT_CODE,
plus the tests and the golden set: a new task is a new test, not a new release.
The judge's own model setting lives under eval/ for the same reason: a change to the
judge makes a new judge to validate, not a new release of the agent.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from harness import ROOT

RELEASE_PATHS = (
    "agent", "app", "channel", "policy", "sandbox", "harness",
    "run.py", "settings.yaml", "switches.yaml", "pricing.yaml", "requirements.txt",
)
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".tmp", ".swp"}
SKIP_NAMES = {".DS_Store", "Zone.Identifier"}
PREFIX = "r-"
LENGTH = 12


def _files(root: Path):
    for entry in RELEASE_PATHS:
        path = root / entry
        if path.is_file():
            yield path
        elif path.is_dir():
            for found in sorted(path.rglob("*")):
                if not found.is_file():
                    continue
                if SKIP_DIRS & set(found.relative_to(root).parts):
                    continue
                if found.suffix in SKIP_SUFFIXES or found.name in SKIP_NAMES or found.name.endswith(":Zone.Identifier"):
                    continue
                yield found


def manifest(root: Path | None = None) -> dict[str, str]:
    """{path relative to the root: sha256 of its bytes} for every file in the release."""
    root = Path(root or ROOT)
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in _files(root)}


def identify(files: dict[str, str]) -> str:
    """The ID of a manifest: the same files with the same bytes give the same ID, and a
    file added, removed, renamed or edited gives another."""
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + files[name].encode() + b"\n")
    return PREFIX + digest.hexdigest()[:LENGTH]


def current(root: Path | None = None) -> str:
    """The ID of the tree on disk now."""
    return identify(manifest(root))


_LOADED: dict[str, str] = {}


def loaded(root: Path | None = None) -> str:
    """The ID of the tree as this process first saw it, which is the code it is running. A process that loaded its code
    before a file changed on disk keeps reporting the ID it loaded: the new one takes effect on restart. The app and the
    spans use this, so a rollback shows in the traces only for processes started after it."""
    key = str(Path(root or ROOT))
    if key not in _LOADED:
        _LOADED[key] = current(root)
    return _LOADED[key]


def changed(old: dict[str, str], new: dict[str, str]) -> list[str]:
    """The files added, removed or edited between two manifests."""
    return sorted(name for name in set(old) | set(new) if old.get(name) != new.get(name))


if __name__ == "__main__":
    print(current())
