#!/usr/bin/env python3
"""Check a recorded Lean audit against an independent scope and a public policy receipt."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch

PREFIX = "CERTIFICATE_AUDIT "
SCHEMA = "certificate-audit/v1"
SUMMARY = "certificate-review/v1"
require = batch.require


def distinct(names, *, empty=False):
    require(isinstance(names, list) and (empty or names)
            and all(batch.clean_text(n) and n.strip() == n for n in names)
            and len(names) == len(set(names)), "Expected distinct names in the audit scope.")
    return names


def check_scope(obj):
    require(isinstance(obj, dict) and obj.get("schema") == "certificate-scope/v1"
            and {"modules", "roots"} <= set(obj) <= {"schema", "modules", "roots", "axiom_limits"},
            "Invalid certificate scope.")
    distinct(obj["modules"])
    roots = distinct(obj["roots"])
    limits = obj.get("axiom_limits", {})
    require(isinstance(limits, dict) and limits.keys() <= set(roots), "Unrecognized root limit.")
    for names in limits.values():
        require(set(distinct(names, empty=True)) <= set(batch.PERMITTED), "Limit exceeds policy.")
    return obj


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def verify(receipt, scope_bytes, log_bytes, exit_code, banner, baseline=None):
    require(type(exit_code) is int and exit_code == 0, "Lean did not exit successfully.")
    profile, _, _ = batch.standard_files()
    batch.metadata(receipt)
    require(all(receipt[k] == profile[k] for k in ("version", "document", "sha256",
            "audit_sha256", "permitted_axioms")), "Receipt does not match the bundled public policy.")
    require(batch.clean_text(banner), "Supply the compiler identity for the reviewed build.")
    batch.verify_compiler(receipt, banner)
    scope = check_scope(batch.parse_json(scope_bytes))
    lines = [line[len(PREFIX):] for line in log_bytes.splitlines() if line.startswith(PREFIX.encode())]
    require(len(lines) == 1, "Expected exactly one complete audit result.")
    report = batch.parse_json(lines[0])
    require(isinstance(report, dict) and set(report) == {"schema","modules","roots","permitted"}
            and report["schema"] == SCHEMA and report["permitted"] == receipt["permitted_axioms"],
            "Unexpected report or axiom policy.")
    modules, roots = report["modules"], report["roots"]
    require(isinstance(modules, list) and all(isinstance(m, dict) and set(m) == {"name","declarations"}
            and type(m["declarations"]) is int and m["declarations"] > 0 for m in modules)
            and [m["name"] for m in modules] == scope["modules"], "Module coverage differs from the plan.")
    require(isinstance(roots, list) and all(isinstance(r, dict) and set(r) == {"name","axioms"} for r in roots)
            and [r["name"] for r in roots] == scope["roots"], "Theorem coverage differs from the plan.")
    previous = None
    if baseline is not None:
        require(isinstance(baseline, dict) and baseline.get("schema") == SUMMARY
                and baseline.get("binding") == receipt and baseline.get("scope_sha256") == batch.sha(scope_bytes)
                and baseline.get("status") == "report_consistent", "Baseline scope or trust settings changed.")
        digest = baseline.get("summary_sha256")
        require(digest == batch.sha(canonical({k:v for k,v in baseline.items() if k != "summary_sha256"})),
                "Baseline summary changed.")
        previous = baseline.get("axioms_by_root")
        require(isinstance(previous,dict) and set(previous) == set(scope["roots"]),
                "Baseline root set does not match.")
    by_root = {}
    for row in roots:
        name = row["name"]
        used = set(distinct(row["axioms"], empty=True))
        ceiling = set(scope.get("axiom_limits", {}).get(name, batch.PERMITTED))
        require(used <= ceiling, f"Root {name} exceeds its axiom limit.")
        if previous is not None:
            earlier = set(distinct(previous[name], empty=True))
            require(earlier <= ceiling and used <= earlier, f"Root {name} widened its trust basis.")
        by_root[name] = sorted(used)
    result = {
        "schema": SUMMARY, "status": "report_consistent", "binding": receipt,
        "scope_sha256": batch.sha(scope_bytes), "log_sha256": batch.sha(log_bytes),
        "modules": modules, "axioms_by_root": by_root,
        "baseline_sha256": baseline["summary_sha256"] if previous is not None else None,
        "limits": "Checks report consistency only. Review scope, source identity and the mathematical bridge separately."
    }
    result["summary_sha256"] = batch.sha(canonical(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--record", required=True, help="receipt from start in this workspace")
    parser.add_argument("--scope", required=True, help="independent module and theorem list")
    parser.add_argument("--log", required=True, help="unmodified plain Lean output from the review file")
    parser.add_argument("--exit-code", required=True, type=int, help="actual exit code of that Lean process")
    parser.add_argument("--lean-version", required=True, help="compiler banner for that run")
    parser.add_argument("--baseline", help="trusted previous full review JSON for this scope")
    args = parser.parse_args()
    try:
        names = [args.record, args.scope, args.log]
        sizes = [batch.MAX_METADATA, batch.MAX_METADATA, batch.MAX_DOCUMENT]
        if args.baseline is not None:
            names.append(args.baseline)
            sizes.append(batch.MAX_DOCUMENT)
        def load():
            return [batch.read_file(Path.cwd(), batch.receipt_path(name), limit)
                    for name, limit in zip(names, sizes, strict=True)]
        raw = load()
        result = verify(batch.parse_metadata(raw[0]), raw[1], raw[2], args.exit_code, args.lean_version,
                        batch.parse_json(raw[3]) if args.baseline is not None else None)
        require(raw == load(), "An audit input changed during the review.")
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode("utf-8"))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.exit(1, f"Audit not established. {reason}\n")


if __name__ == "__main__":
    main()
