#!/usr/bin/env python3
"""Preview-first, project-local NEW-project installer. Never trusts Hooks for the user."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import shlex
import sys
import uuid

SOURCE = Path(__file__).resolve().parent
sys.path.insert(0, str(SOURCE / "src"))
from cowork_next import __version__
from cowork_next.common import CoworkError, require, safe_path, atomic_write, digest
from cowork_next.config import parse_config

RUNTIME = (
    "LICENSE",
    "SKILL.md",
    "agents/openai.yaml",
    "examples/minimal.toml",
    "examples/pair.toml",
    "examples/team.toml",
    "examples/writing.toml",
    "references/CLI.md",
    "references/INSTALL.md",
    "references/INTEGRATION.md",
    "references/OPERATIONS.md",
    "references/ORIGIN.md",
    "references/WATCH.md",
    "references/WORKFLOW.md",
    "scripts/cowork.py",
    "scripts/cowork_hook.py",
    "scripts/cowork_watch.py",
    "scripts/demo.py",
    "scripts/restore_backup.py",
    "src/cowork_next/__init__.py",
    "src/cowork_next/cli.py",
    "src/cowork_next/common.py",
    "src/cowork_next/communication.py",
    "src/cowork_next/config.py",
    "src/cowork_next/engine.py",
    "src/cowork_next/hooks.py",
    "src/cowork_next/knowledge.py",
    "src/cowork_next/legacy_v3.py",
    "src/cowork_next/observer.py",
    "src/cowork_next/output.py",
    "src/cowork_next/overview.py",
    "src/cowork_next/participants.py",
    "src/cowork_next/policy.py",
    "src/cowork_next/presentation.py",
    "src/cowork_next/requests.py",
    "src/cowork_next/schema.sql",
    "src/cowork_next/store.py",
    "src/cowork_next/views.py",
)

START = "<!-- cowork-next:begin -->"
END = "<!-- cowork-next:end -->"
SNIPPET = f"""{START}
## Cowork Next
This project uses `.agents/skills/cowork/SKILL.md`. Respect `.codex/cowork.paused` at this project and its ancestors. Assigned research sessions bind once
using the session ID reported by the local Hook, preserve their own `/goal`, and use
bounded collaboration checkpoints. External messages and user notes are not Goal changes.
Installers/observers do not claim researcher identities. Do not auto-load all mail or HOT.
{END}
"""


def merge_agents(old: str) -> str:
    require(old.count(START) == old.count(END) and old.count(START) <= 1, "malformed AGENTS managed markers")
    if START in old:
        a, b = old.index(START), old.index(END)
        require(a < b, "reversed AGENTS managed markers")
        return old[:a] + SNIPPET.rstrip("\n") + old[b + len(END):]
    return old.rstrip("\n") + ("\n\n" if old else "") + SNIPPET


def merge_hooks(old: str | None, root: Path) -> bytes:
    obj = json.loads(old) if old else {}
    require(isinstance(obj, dict), "hooks.json must be an object")
    hooks = obj.setdefault("hooks", {})
    require(isinstance(hooks, dict), "hooks must be an event map")
    command = " ".join(shlex.quote(str(x)) for x in [sys.executable, "-B", root / ".agents/skills/cowork/scripts/cowork_hook.py", "--root", root])
    for event in ("SessionStart", "PreToolUse", "PostToolUse", "PostCompact", "Stop", "SessionEnd"):
        groups = hooks.setdefault(event, [])
        require(isinstance(groups, list), "Hook event must contain matcher groups")
        ours = []
        for g in groups:
            require(isinstance(g, dict) and isinstance(g.get("hooks"), list), "invalid existing Hook group")
            for h in g["hooks"]:
                if isinstance(h, dict) and "cowork_hook.py" in str(h.get("command", "")):
                    require(h["command"] == command, "another Cowork Hook command exists; refuse duplicate or implicit upgrade")
                    ours.append(h)
        require(len(ours) <= 1, "duplicate existing Cowork handlers")
        if not ours:
            handler = {"type": "command", "command": command, "timeout": 3}
            if event in {"SessionStart", "PreToolUse", "PostToolUse"}:
                handler["additionalContextLimit"] = 2000
            group = {"hooks": [handler]}
            if event in {"PreToolUse", "PostToolUse"}:
                group["matcher"] = ".*"
            groups.append(group)
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def planned_files(root: Path, config_file: Path) -> tuple[dict[str, bytes], list[str]]:
    root = root.expanduser().resolve()
    from cowork_next.common import require_active
    require_active(root)
    require(root.is_dir(), "project root must already exist")
    require(root != SOURCE and not root.is_relative_to(SOURCE), "do not install into the distribution")
    require(not (root / ".cowork-distribution").exists(), "distribution is not a project")
    require(config_file.is_file() and not config_file.is_symlink(), "expected a reviewed local TOML file")
    raw = config_file.read_text(encoding="utf-8")
    parse_config(raw)
    marker = safe_path(root, ".agents/skills/cowork/INSTALL_MANIFEST.json")
    project_area = safe_path(root, "cowork")
    if project_area.exists() and any(project_area.iterdir()) and not marker.exists():
        raise CoworkError("cowork already contains data or old infrastructure; this release installs NEW projects only")
    files: dict[str, bytes] = {}
    for rel in RUNTIME:
        files[".agents/skills/cowork/" + rel] = safe_path(SOURCE, rel, must_exist=True).read_bytes()
    files["cowork/project.toml"] = raw.encode()
    files["cowork/PROTOCOL.md"] = safe_path(SOURCE, "templates/PROTOCOL.md", must_exist=True).read_bytes()
    files["cowork/HOT.md"] = safe_path(SOURCE, "templates/HOT.md", must_exist=True).read_bytes()
    launcher = '''#!/usr/bin/env python3
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".agents/skills/cowork/src"))
from cowork_next.cli import main
if __name__ == "__main__":
    raise SystemExit(main(default_root=str(ROOT)))
'''
    files["cowork/tools/cowork.py"] = launcher.encode()
    watch_launcher = """#!/usr/bin/env python3
from pathlib import Path
import runpy
import sys
ROOT = Path(__file__).resolve().parents[2]
if not any(a == '--root' or a.startswith('--root=') for a in sys.argv[1:]):
    sys.argv[1:1] = ['--root', str(ROOT)]
runpy.run_path(str(ROOT / '.agents/skills/cowork/scripts/cowork_watch.py'), run_name='__main__')
"""
    files["cowork/tools/cowork_watch.py"] = watch_launcher.encode()
    ap = safe_path(root, "AGENTS.md")
    old_agents = ap.read_text(encoding="utf-8") if ap.exists() else ""
    files["AGENTS.md"] = merge_agents(old_agents).encode()
    hp = safe_path(root, ".codex/hooks.json")
    files[".codex/hooks.json"] = merge_hooks(hp.read_text() if hp.exists() else None, root)
    gi = safe_path(root, ".gitignore")
    original = gi.read_bytes() if gi.exists() else b""
    patterns = [b"/.codex/hooks.json", b"/cowork/.state/", b"/cowork/project.toml",
                b"/.cowork-next-install-backups/", b"/.cowork-next-install.lock",
                b"/.agents/skills/cowork/INSTALL_MANIFEST.json", b"/cowork/legacy-v3/"]
    missing = [p for p in patterns if p not in original.splitlines()]
    if missing:
        original += (b"\n" if original and not original.endswith(b"\n") else b"")
        original += b"# Local Cowork configuration and state\n" + b"\n".join(missing) + b"\n"
    files[".gitignore"] = original
    files[".agents/skills/cowork/INSTALL_MANIFEST.json"] = (json.dumps({"version": __version__,
        "files": {rel: digest(b) for rel, b in sorted(files.items())}}, indent=2) + "\n").encode()
    for rel, contents in files.items():
        dst = safe_path(root, rel)
        if dst.exists():
            require(dst.is_file(), f"not a regular file: {rel}")
            if rel not in {".gitignore", "AGENTS.md", ".codex/hooks.json", ".agents/skills/cowork/INSTALL_MANIFEST.json"}:
                require(dst.read_bytes() == contents, f"existing file differs: {rel}; refuse overwrite/downgrade")
    warnings = ["Check already tracked files before sharing. Ignore rules do not remove past commits.", "Hooks are NOT trusted automatically. Review in your actual Codex client; test real tool/goal/compaction events."]
    if (root / "AGENTS.override.md").exists():
        warnings.append("AGENTS.override.md may override the entry; review effective instructions without overwriting it.")
    config_toml = safe_path(root, ".codex/config.toml")
    if config_toml.is_file() and "[hooks" in config_toml.read_text():
        warnings.append("Inline project Hooks also exist; both sources may run. Review duplicates manually.")
    return files, warnings


def _put(path: Path, data: bytes, mode: int | None = None) -> None:
    atomic_write(path, data, mode)


def install(root: Path, config_file: Path, *, apply: bool = False, expected: str | None = None) -> dict:
    root = root.expanduser().resolve()
    files, warnings = planned_files(root, config_file)
    changes = [rel for rel, b in files.items() if not (root / rel).exists() or (root / rel).read_bytes() != b]
    report = {"project": str(root), "version": __version__, "preview": not apply, "changes": changes,
              "warnings": warnings, "initialized": False, "real_codex_verified": False}
    report["plan"] = digest({"project": str(root), "changes": changes,
                             "contents": {p: digest(b) for p, b in files.items()}})
    if expected is not None:
        require(expected == report["plan"], "project or plan changed. Preview again.")
    if not apply or not changes:
        return report
    lock_path = safe_path(root, ".cowork-next-install.lock")
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Recompute under the install lock; no live-upgrade mode exists in this release.
        current, warnings = planned_files(root, config_file)
        require(files == current and changes == [rel for rel, b in current.items() if not (root / rel).exists() or (root / rel).read_bytes() != b], "project changed after preview; retry")
        originals = {}
        for rel in changes:
            p = safe_path(root, rel)
            originals[rel] = (p.read_bytes(), p.stat().st_mode & 0o777) if p.exists() else None
        backup = safe_path(root, ".cowork-next-install-backups/" + uuid.uuid4().hex)
        backup.mkdir(parents=True)
        for rel, old in originals.items():
            if old:
                b = backup / rel
                atomic_write(b, old[0], old[1])
        atomic_write(backup / "manifest.json", json.dumps({"changed": changes, "previously_absent": [r for r,o in originals.items() if o is None]}, indent=2).encode())
        attempted = []
        # Retain only directories that predated this attempt; failed installs remain retryable.
        absent_dirs = set()
        for rel in changes:
            parent = (root / rel).parent
            while parent != root:
                if not parent.exists(): absent_dirs.add(parent)
                parent = parent.parent
        try:
            for rel in changes:
                attempted.append(rel)
                _put(safe_path(root, rel), files[rel], originals[rel][1] if originals[rel] else (0o600 if rel == "cowork/project.toml" else 0o644))
        except BaseException:
            for rel in reversed(attempted):
                p = safe_path(root, rel)
                old = originals[rel]
                if old is None:
                    if p.exists(): p.unlink()
                else:
                    atomic_write(p, old[0], old[1])
            for directory in sorted(absent_dirs, key=lambda p: len(p.parts), reverse=True):
                try: directory.rmdir()
                except (FileNotFoundError, OSError): pass  # Do not remove someone else's content.
            raise
        report["backup"] = str(backup)
        report["next"] = "Run python3 cowork/tools/cowork.py init; then doctor; review/trust Hooks yourself. No research identities have been claimed."
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True)
    p.add_argument("--config", required=True, help="reviewed project TOML, copied on initial install")
    p.add_argument("--apply", metavar="PLAN", help="apply the exact plan printed by a previous preview")
    args = p.parse_args(argv)
    if not args.project.strip() or not args.config.strip():
        p.error("both target and configuration must be explicit")
    try:
        result = install(Path(args.project), Path(args.config), apply=args.apply is not None, expected=args.apply)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (CoworkError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
