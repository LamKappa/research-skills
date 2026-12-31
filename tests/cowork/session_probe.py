"""Local acceptance evidence only; never consumes mail or changes research state."""
from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import os
import time
import re
import tomllib
from urllib.parse import quote


def require_unpaused(path):
    # Standalone helper. Check both the run directory and the project bound by the plan.
    for directory in reversed((path, *path.parents)):
        try:
            (directory / '.codex/cowork.paused').lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise ValueError('cannot verify Cowork pause status') from None
        raise ValueError('Cowork paused by project owner')


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def exclusive(path, value):
    with path.open("xb") as stream:
        stream.write(encoded(value))


def initialize(run, root, seconds, windows):
    if seconds < 0 or windows < 1:
        raise ValueError("invalid acceptance thresholds")
    require_unpaused(root.resolve())
    require_unpaused(run.resolve())
    config = tomllib.loads((root / "cowork/project.toml").read_text())
    roles = [agent["id"] for agent in config["agents"]]
    if not roles or len(set(roles)) != len(roles) or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:@/+-]{0,63}", role) or ".." in role or role.endswith("/") for role in roles):
        raise ValueError("unsafe or duplicate configured role")
    goal_refs = [config["project"].get("goal_ref", "GOAL.md")] + [agent.get("goal_ref", config["project"].get("goal_ref", "GOAL.md")) for agent in config["agents"]]
    files = sorted(set(goal_refs + ["cowork/project.toml", ".codex/hooks.json"]))
    if any(Path(name).is_absolute() or ".." in Path(name).parts or not (root / name).resolve().is_relative_to(root.resolve()) for name in files):
        raise ValueError("goal reference escapes project")
    plan = {"schema_version": 1, "roles": roles, "root": str(root), "start_unix": time.time(),
            "minimum_seconds": seconds, "minimum_windows": windows,
            "minimum_auto_continuations": 3,
            "originals": {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in files}}
    run.mkdir(parents=True, exist_ok=False)
    exclusive(run / "plan.json", plan)
    exclusive(run / "plan.sha256.json", {"sha256": hashlib.sha256((run / "plan.json").read_bytes()).hexdigest()})
    return plan


def load_plan(run):
    require_unpaused(run.resolve())
    raw = (run / "plan.json").read_bytes()
    expected = json.loads((run / "plan.sha256.json").read_text())["sha256"]
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("coordinator plan changed; preserve evidence and stop")
    plan = json.loads(raw)
    require_unpaused(Path(plan['root']).resolve())
    return plan


def check_role(plan, role):
    if role not in plan.get("roles", ["receiver", "sender"]):
        raise ValueError("role not in coordinator plan")


def checkpoint(run, role, phase, observed, action):
    plan = load_plan(run)
    check_role(plan, role)
    path = run / (quote(role, safe="") + "-windows.jsonl")
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        previous = [json.loads(line) for line in stream if line.strip()]
        now = time.time()
        if previous and now - previous[-1]["at_unix"] < 80:
            raise ValueError("window too early: at least 80 real seconds between checkpoints")
        row = {"window": len(previous) + 1, "at_unix": now,
               "wall_elapsed_seconds": now - plan["start_unix"],
               "phase": phase, "observed_hook_ids": observed, "action": action}
        stream.seek(0, os.SEEK_END)
        stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
        return row


def report(run, role):
    plan = load_plan(run)
    check_role(plan, role)
    root = Path(plan["root"])
    rows_path = run / (quote(role, safe="") + "-windows.jsonl")
    rows = [json.loads(line) for line in rows_path.read_text().splitlines()] if rows_path.exists() else []
    verified_path = run / "coordinator-turns.json"
    verified = json.loads(verified_path.read_text()) if verified_path.exists() else {}
    # Only the coordinator adds app-observed turn IDs; missing evidence stays missing.
    turns = verified.get(role, {}).get("automatic_turn_ids", [])
    unchanged = all(hashlib.sha256((root / name).read_bytes()).hexdigest() == expected
                    for name, expected in plan["originals"].items())
    elapsed = time.time() - plan["start_unix"]
    gates = {"duration": elapsed >= plan["minimum_seconds"],
             "windows": len(rows) >= plan["minimum_windows"],
             "automatic_continuations": len(set(turns)) >= plan["minimum_auto_continuations"],
             "originals_unchanged": unchanged}
    return {"role": role, "wall_elapsed_seconds": elapsed, "windows": len(rows),
            "independently_recorded_auto_continuations": len(set(turns)), "gates": gates,
            "runtime_gates_pass": all(gates.values()),
            "behavioral_acceptance": "separate coordinator review required; never inferred from runtime gates"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["init", "checkpoint", "report"])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--seconds", type=int, default=1200)
    parser.add_argument("--windows", type=int, default=12)
    parser.add_argument("--role")
    parser.add_argument("--phase", default="observe")
    parser.add_argument("--observed-id", action="append", default=[])
    parser.add_argument("--action", default="normal tool boundary")
    args = parser.parse_args()
    try:
        if args.mode == "init":
            if args.root is None:
                raise ValueError("--root required")
            result = initialize(args.run.resolve(), args.root.resolve(), args.seconds, args.windows)
        else:
            if not args.role:
                raise ValueError("--role required")
            result = checkpoint(args.run, args.role, args.phase, args.observed_id, args.action) if args.mode == "checkpoint" else report(args.run, args.role)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
