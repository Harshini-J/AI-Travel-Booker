"""Release snapshots, rollback, and the query that shows what is running.

    python -m ops.rollback snapshot            # record the release on disk now (make app and make serve do this)
    python -m ops.rollback list                # the releases seen, newest last, and what each changed
    python -m ops.rollback rollback            # show what rolling back to the previous release would change
    python -m ops.rollback rollback --yes      # do it (then restart: make serve)
    python -m ops.rollback rollback --to ID    # to a named release
    python -m ops.rollback seen --since TIME   # which release each session, run or span since TIME carries

A release is the hash of every file a release can change (harness/release.py), as it is on disk. A commit is not enough: a prompt edited
on disk with nothing committed is a new release, and the only copy of the old one is the one a snapshot kept. `snapshot` copies the
release's files to state/releases/<id>/files/ with a manifest, and records its parent (the release seen just before it) in
state/releases/index.jsonl. `rollback` restores the previous release's files, after snapshotting the current one so the rollback can itself
be undone with `rollback --to <that id>`. It checks that the tree then hashes to the target.

What rolls back: the files in harness.release.RELEASE_PATHS: the agent, the app, the channel, the policy file and hook, the sandbox
code, the harness, the three config files and requirements. What does not: the sandbox's data, memory, the approval and checkpoint stores,
results/ and traces/ (state is not code; purge poisoned state with the runbook's own steps).

All sessions or a share: a share of sessions on the old release is possible only where the two releases differ in prompts and tool
definitions alone, because only those can be read per session. Releases here differ in code (the hook, the registry, the sandbox),
so rollback is for all sessions: the whole tree goes back and the app restarts. Say so in the drill.

This tool is outside the agent. Nothing in agent/ imports it, and ops/ is not in the release hash, so changing it makes no new release.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from harness import ROOT, release


def releases_dir() -> Path:
    path = Path(os.environ.get("PROJECT_RELEASES_DIR") or ROOT / "state" / "releases")
    path.mkdir(parents=True, exist_ok=True)
    return path


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _index(folder: Path) -> list[dict]:
    path = folder / "index.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _append(folder: Path, event: dict) -> None:
    with (folder / "index.jsonl").open("a") as handle:
        handle.write(json.dumps(event) + "\n")


def _git(root: Path) -> dict:
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20)
        if head.returncode != 0:
            return {"commit": None, "dirty": None}
        from harness.records import NOT_CODE
        status = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--", ".", *NOT_CODE],
                                capture_output=True, text=True, timeout=20)
        return {"commit": head.stdout.strip(), "dirty": bool(status.stdout.strip())}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}


def snapshot(root: Path | None = None, folder: Path | None = None) -> dict:
    """Keep the release on disk now. Idempotent: a release already kept is not copied again and has no new event."""
    root, folder = Path(root or ROOT), Path(folder or releases_dir())
    files = release.manifest(root)
    rid = release.identify(files)
    target = folder / rid
    if (target / "manifest.json").exists():
        kept = json.loads((target / "manifest.json").read_text())
        git = _git(root)
        last = [e for e in _index(folder) if e["event"] == "observed" and e["id"] == rid]
        known = (last[-1]["commit"], last[-1]["dirty"]) if last else (kept.get("commit"), kept.get("dirty"))
        if (git["commit"], git["dirty"]) != known:
            # The same files, now committed (or on another commit): note it, so the release is tied to the commit it ran from.
            _append(folder, {"event": "observed", "id": rid, "at": now(), "commit": git["commit"], "dirty": git["dirty"]})
        return kept
    seen = [e for e in _index(folder) if e["event"] == "snapshot"]
    parent = seen[-1]["id"] if seen else None
    for name in files:
        dest = target / "files" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / name, dest)
    manifest = {"id": rid, "created_at": now(), "parent": parent, "files": files, **_git(root)}
    (target / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    _append(folder, {"event": "snapshot", "id": rid, "at": manifest["created_at"], "parent": parent, "commit": manifest["commit"]})
    return manifest


def load(rid: str, folder: Path | None = None) -> dict:
    path = Path(folder or releases_dir()) / rid / "manifest.json"
    if not path.exists():
        raise ValueError(f"release {rid} was never snapshotted; releases kept: " + ", ".join(sorted(p.name for p in path.parent.parent.glob("r-*"))))
    return json.loads(path.read_text())


def plan(target: dict, root: Path | None = None) -> dict:
    """What restoring `target` changes on disk: {"write": [...], "delete": [...]} (paths, in release scope only)."""
    root = Path(root or ROOT)
    now_files = release.manifest(root)
    return {"write": sorted(n for n, h in target["files"].items() if now_files.get(n) != h),
            "delete": sorted(n for n in now_files if n not in target["files"])}


def rollback(to: str | None = None, *, apply: bool = False, root: Path | None = None, folder: Path | None = None) -> dict:
    """Plan, and with apply=True do, a rollback to `to`, or to the previous release when none is named. The current release is
    snapshotted first. Returns {"from", "to", "write", "delete", "applied", "at"}; raises if the target is unknown or the tree does not
    hash to it afterwards (in which case the current release is restored from its snapshot before raising)."""
    root, folder = Path(root or ROOT), Path(folder or releases_dir())
    current = snapshot(root, folder)
    target_id = to or current["parent"]
    if not target_id:
        raise ValueError("there is no previous release: this is the first one kept")
    if target_id == current["id"]:
        raise ValueError(f"the tree is already release {target_id}")
    target = load(target_id, folder)
    changes = plan(target, root)
    result = {"from": current["id"], "to": target_id, **changes, "applied": False, "at": None}
    if not apply:
        return result
    for name in changes["delete"]:
        (root / name).unlink()
    for name in changes["write"]:
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(folder / target_id / "files" / name, dest)
    if release.current(root) != target_id:
        _restore(current, root, folder)
        raise RuntimeError(f"after the rollback the tree is {release.current(root)}, not {target_id}; the previous state was restored")
    result.update(applied=True, at=now())
    _append(folder, {"event": "rollback", "from": current["id"], "to": target_id, "at": result["at"],
                     "write": changes["write"], "delete": changes["delete"]})
    return result


def _restore(manifest: dict, root: Path, folder: Path) -> None:
    for name in release.manifest(root):
        if name not in manifest["files"]:
            (root / name).unlink()
    for name, digest in manifest["files"].items():
        if release.manifest(root).get(name) != digest:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder / manifest["id"] / "files" / name, root / name)


def _release_in(value):
    """The release ID anywhere in a parsed line: a top-level `release`, or a `release`, `release_id` or `release.id` key in
    nested attributes (OpenTelemetry spans keep theirs in an attributes mapping)."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("release", "release_id", "release.id", "app.release") and isinstance(inner, str) and inner.startswith("r-"):
                return inner
        for inner in value.values():
            found = _release_in(inner)
            if found:
                return found
    elif isinstance(value, list):
        for inner in value:
            found = _release_in(inner)
            if found:
                return found
    return None


def _time_of(line: dict):
    for key in ("at", "started", "start_time", "startTimeUnixNano", "timestamp", "time"):
        value = line.get(key)
        if isinstance(value, str):
            return value
        if isinstance(value, (int, float)) and key == "startTimeUnixNano":
            return datetime.fromtimestamp(value / 1e9, timezone.utc).isoformat()
    return None


def seen(since: str, root: Path | None = None) -> dict:
    """{release id: {"count": n, "first": time, "last": time, "kinds": {kind: n}}} for everything started at or after `since` (an ISO
    time): console sessions (traces/*.jsonl `session_start`), run.py runs (results/**/*.json), and spans (traces/*.spans.jsonl), each counted
    once. The query that shows new spans carry the rolled-back release."""
    root = Path(root or ROOT)
    out: dict[str, dict] = {}

    def add(rid, at, kind):
        if not rid or not at or at < since:
            return
        row = out.setdefault(rid, {"count": 0, "first": at, "last": at, "kinds": {}})
        row["count"] += 1
        row["first"], row["last"] = min(row["first"], at), max(row["last"], at)
        row["kinds"][kind] = row["kinds"].get(kind, 0) + 1

    for path in sorted((root / "traces").glob("*.jsonl")) if (root / "traces").exists() else []:
        spans = path.name.endswith(".spans.jsonl")
        for text in path.read_text().splitlines():
            try:
                line = json.loads(text)
            except json.JSONDecodeError:
                continue
            if spans:
                add(_release_in(line), _time_of(line), "span")
            elif line.get("type") == "session_start":
                add(_release_in(line), _time_of(line), "session")
    for path in sorted((root / "results").rglob("*.json")) if (root / "results").exists() else []:
        if "discarded" in path.parts:
            continue
        try:
            record = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(record, dict) and record.get("run_id"):
            add(record.get("release"), record.get("started"), "run")
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("snapshot", "list", "rollback", "seen"))
    parser.add_argument("--to")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--since")
    args = parser.parse_args(argv)
    if args.command == "snapshot":
        m = snapshot()
        observed = [e for e in _index(releases_dir()) if e["event"] == "observed" and e["id"] == m["id"]]
        commit, dirty = (observed[-1]["commit"], observed[-1]["dirty"]) if observed else (m["commit"], m["dirty"])
        print(f"release {m['id']} kept (parent {m['parent']}); last seen on commit {str(commit)[:10]}, dirty {dirty}")
    elif args.command == "list":
        here = release.current()
        for e in _index(releases_dir()):
            if e["event"] == "rollback":      # a rollback names the release it left and the one it returned to, not an `id`
                print(f"{e['at']}  rollback  {e['from']} -> {e['to']}")
                continue
            mark = "  <- on disk now" if e["id"] == here and e["event"] == "snapshot" else ""
            extra = f" on commit {str(e['commit'])[:10]}, dirty {e['dirty']}" if e["event"] == "observed" else ""
            print(f"{e['at']}  {e['event']:9} {e['id']}{extra}{mark}")
    elif args.command == "rollback":
        try:
            r = rollback(args.to, apply=args.yes)
        except (ValueError, RuntimeError) as exc:
            print(f"cannot roll back: {exc}")
            return 1
        verb = "rolled back" if r["applied"] else "would roll back"
        print(f"{verb} {r['from']} -> {r['to']}: write {len(r['write'])}, delete {len(r['delete'])}")
        for name in r["write"]:
            print("  write ", name)
        for name in r["delete"]:
            print("  delete", name)
        if r["applied"]:
            print(f"\nrestart the app (make serve) for it to take effect. To undo: python -m ops.rollback rollback --to {r['from']} --yes")
            print(f"to see new sessions carry it: python -m ops.rollback seen --since {r['at']}")
        else:
            print("\nnothing changed. Add --yes to do it.")
    else:
        if not args.since:
            parser.error("seen needs --since TIME, an ISO time such as 2026-12-04T09:00:00")
        found = seen(args.since)
        if not found:
            print(f"no session or run started since {args.since}. A console session keeps the release it started with: "
                  "start a new session (New session in the console) after the restart.")
        for rid, row in sorted(found.items(), key=lambda kv: kv[1]["first"]):
            print(f"{rid}  {row['count']:4}  first {row['first']}  last {row['last']}  {row['kinds']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
