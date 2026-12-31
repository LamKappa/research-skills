from __future__ import annotations

import tomllib
from typing import Any
from .common import bounded_int, ident, require, text, relative_ref

DEFAULTS = {
    "fanout": 2, "batch_items": 3, "batch_chars": 1200, "epoch_chars": 6000,
    "recovery_chars": 2500, "critical_chars": 1200, "pending_limit": 200,
    "action_reserve_chars": 1200,
    "remind_after_checkpoints": 8, "max_emissions": 2, "check_interval_seconds": 15,
    "presentation_lease_seconds": 30, "work_stale_seconds": 86400,
    "focus_review_seconds": 7200, "hot_limit": 5, "hot_ttl_seconds": 604800,
    "gate_after_checkpoints": 3, "feedback_cooldown_seconds": 7200,
    "ordinary_unread_reminder_seconds": 120,
    "ordinary_read_reminder_seconds": 600,
}
MODULES = {"notes", "requests", "focus", "routing", "knowledge", "hot", "gate"}
LIMITS = {
    "fanout": (1, 20), "batch_items": (1, 20), "batch_chars": (400, 8000),
    "epoch_chars": (1000, 50000), "recovery_chars": (600, 8000),
    "critical_chars": (300, 8000), "pending_limit": (5, 5000),
    "action_reserve_chars": (0, 8000),
    "remind_after_checkpoints": (2, 1000), "max_emissions": (1, 5),
    "check_interval_seconds": (0, 3600), "presentation_lease_seconds": (5, 600),
    "work_stale_seconds": (60, 2592000), "focus_review_seconds": (60, 2592000),
    "hot_limit": (1, 20), "hot_ttl_seconds": (60, 2592000),
    "gate_after_checkpoints": (1, 100), "feedback_cooldown_seconds": (1, 2592000),
    "ordinary_unread_reminder_seconds": (60, 2592000),
    "ordinary_read_reminder_seconds": (60, 2592000),
}


def ordinary_reminder_policy(explicit: dict[str, Any]) -> dict[str, int]:
    """Resolve only reminder settings; omitted values follow current defaults."""
    require(isinstance(explicit, dict), "policy must be a table")
    unread_key = "ordinary_unread_reminder_seconds"
    read_key = "ordinary_read_reminder_seconds"
    unread = bounded_int(explicit.get(unread_key, DEFAULTS[unread_key]), unread_key, *LIMITS[unread_key])
    read = bounded_int(explicit.get(read_key, max(DEFAULTS[read_key], unread)), read_key, *LIMITS[read_key])
    require(read >= unread, "read ordinary reminders must be no more frequent than unread reminders")
    return {unread_key: unread, read_key: read}


def parse_config(raw: str) -> dict[str, Any]:
    require(len(raw.encode("utf-8")) <= 128_000, "configuration too large")
    try:
        c = tomllib.loads(raw)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"invalid TOML: {exc}") from exc
    require(set(c) <= {"project", "modules", "policy", "agents", "hot", "hooks"}, "unknown config section")
    p = c.get("project", {})
    require(set(p) <= {"name", "goal_ref"}, "unknown project setting")
    p = {"name": text(p.get("name"), "project.name", 120),
         "goal_ref": relative_ref(p.get("goal_ref", "GOAL.md"))}
    agents = c.get("agents", [])
    require(isinstance(agents, list) and 1 <= len(agents) <= 64, "configure 1..64 agents")
    ids: set[str] = set()
    normalized = []
    for a in agents:
        require(set(a) <= {"id", "role", "goal_ref", "collaborators"}, "unknown agent setting")
        aid = ident(a.get("id"), "agent id", 64)
        require(aid not in ids and aid != "user", "duplicate or reserved agent id")
        ids.add(aid)
        normalized.append({"id": aid, "role": text(a.get("role"), "role", 600),
                           "goal_ref": relative_ref(a.get("goal_ref", p["goal_ref"]))})
        if "collaborators" in a:
            peers = a["collaborators"]
            require(isinstance(peers, list) and len(peers) <= 63,
                    "collaborators must be a list of at most 63 agent IDs")
            peers = [ident(peer, "collaborator id", 64) for peer in peers]
            require(len(set(peers)) == len(peers) and aid not in peers,
                    "collaborators must be unique other agents")
            normalized[-1]["collaborators"] = sorted(peers)
    for a in normalized:
        require(set(a.get("collaborators", [])) <= ids, "unknown collaborator agent")
    enabled = {m: True for m in MODULES}
    enabled["gate"] = False
    require(set(c.get("modules", {})) <= MODULES, "unknown module")
    for k, v in c.get("modules", {}).items():
        require(type(v) is bool, f"module {k} must be boolean")
        enabled[k] = v
    require(not enabled["gate"] or enabled["requests"], "gate depends on requests")
    explicit_policy = c.get("policy", {})
    reminders = ordinary_reminder_policy(explicit_policy)
    policy = DEFAULTS | explicit_policy | reminders
    require(set(policy) == set(DEFAULTS), "unknown policy key")
    for k, (lo, hi) in LIMITS.items():
        bounded_int(policy[k], k, lo, hi)
    require(policy["epoch_chars"] >= policy["batch_chars"], "epoch budget smaller than batch")
    hot = c.get("hot", {})
    require(set(hot) <= {"maintainer"}, "unknown HOT setting")
    maintainer = hot.get("maintainer", "user")
    require(maintainer in ids | {"user"}, "unknown HOT maintainer")
    hooks = c.get("hooks", {})
    require(set(hooks) <= {"enabled"}, "unknown hook setting")
    require(type(hooks.get("enabled", True)) is bool, "hooks.enabled must be boolean")
    return {"project": p, "agents": normalized, "modules": enabled,
            "policy": policy, "hot": {"maintainer": maintainer},
            "hooks": {"enabled": hooks.get("enabled", True)}}
