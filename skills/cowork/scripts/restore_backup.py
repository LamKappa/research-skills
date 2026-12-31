#!/usr/bin/env python3
"""Offline same-project database restore; preview first, explicit paused confirmation."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cowork_next.engine import Engine
from cowork_next.common import CoworkError, require, safe_path, digest


def restore(root: Path, backup: Path, *, apply=False, sessions_paused=False):
    from cowork_next.common import require_active
    require_active(root)
    root = root.resolve(); backup = backup.resolve()
    live = safe_path(root, "cowork/.state/coordination.sqlite3", must_exist=True)
    require(backup.is_file() and not backup.samefile(live), "backup must be a different existing file")
    source = sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)
    try:
        require(source.execute("PRAGMA quick_check").fetchone()[0] == "ok", "backup integrity check failed")
        meta = dict(source.execute("SELECT * FROM meta"))
        require(meta.get("schema") == "4" and Path(meta.get("root", "")).resolve() == root, "backup belongs to another root/schema")
        raw = source.execute("SELECT hash FROM configs ORDER BY rev DESC LIMIT 1").fetchone()[0]
        require(raw == digest((root / "cowork/project.toml").read_bytes()), "backup configuration differs; explicitly restore/review its project.toml separately")
        with Engine(root, readonly=True) as current:
            require(current.project_id == meta["project_id"], "backup belongs to another project_id")
            result = {"project_id": current.project_id, "source": str(backup), "preview": not apply,
                      "restores_research_files": False}
            if not apply: return result
            require(sessions_paused, "pause all writer sessions, then pass --sessions-paused")
            require(not Path(str(live) + "-journal").exists(), "journal exists; active writer or recovery needed, do not overwrite")
            saved = current.backup()
        fd, tmp = tempfile.mkstemp(prefix=".restore-", suffix=".sqlite3", dir=live.parent)
        os.close(fd)
        try:
            destination = sqlite3.connect(tmp)
            try:
                source.backup(destination)
                require(destination.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "restored copy invalid")
                require(dict(destination.execute("SELECT * FROM meta")) == meta, "backup changed while preparing restore")
            finally: destination.close()
            os.chmod(tmp, 0o600)
            with open(tmp, "rb") as f: os.fsync(f.fileno())
            os.replace(tmp, live)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
        with Engine(root) as restored:
            with restored.tx(): restored.event("maintenance.restored", "user", "database", {"previous_backup": saved["path"]})
        return {**result, "previous_backup": saved["path"], "applied": True}
    finally: source.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True);p.add_argument("--backup", required=True)
    p.add_argument("--apply",action="store_true");p.add_argument("--sessions-paused",action="store_true")
    a=p.parse_args()
    try:
        print(json.dumps(restore(Path(a.root),Path(a.backup),apply=a.apply,sessions_paused=a.sessions_paused),ensure_ascii=False,indent=2))
        return 0
    except (CoworkError,OSError,ValueError,sqlite3.Error) as e:
        print(json.dumps({"ok":False,"error":str(e)},ensure_ascii=False));return 2
if __name__=="__main__": raise SystemExit(main())
