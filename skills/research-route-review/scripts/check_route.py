#!/usr/bin/env python3
"""Review a sequence of proof checkpoints and identify what to test next."""

import argparse
import json
import sys
from pathlib import Path
# Isolated Python does not put the script directory on the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from provenance import (
    blocks, fresh_read, read_checkpoint, checkpoint_index, evidence_span, locator_key, normalized,
    other_histories, parallel_uses, project_path, sha, strict_json, used_at,
)


SKILL_DIR = Path(__file__).resolve().parent.parent
BUNDLED_EXAMPLES = SKILL_DIR / "examples"
MISSING_RESTART = "State a testable restart condition and cite new evidence before reopening the strategy."
EVIDENCE_KINDS = {
    "regression",
    "conditional",
    "local_refutation",
    "candidate_refutation",
    "mechanism_refutation",
    "gap_proof",
    "gap_refutation",
    "target_proof",
    "target_refutation",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def field(record, key):
    require(isinstance(record, dict), "Each record must be a JSON object")
    value = record[key]
    require(isinstance(value, str) and value.strip(), f"{key} must be nonempty text")
    return value.strip()


def project_file(name, project):
    return project_path(name, project, require_file=True)


def project_reference(path, project):
    return path.is_relative_to(project / ".agents" / "skills" / "research-route-review" / "references")


def project_example(path, project):
    return path.is_relative_to(project / ".agents" / "skills" / "research-route-review" / "examples")


def load_checkpoint(locator, files, project):
    name, separator, checkpoint_id = locator.rpartition("#")
    require(Path(name).suffix.lower() in (".md", ".markdown"), "A checkpoint must be a Markdown file")
    require(separator and name and checkpoint_id, "Use a project-relative path such as notes.md#id")
    path = project_file(name, project)
    if path not in files:
        by_id = {}
        for block in blocks(read_checkpoint(path)):
            record = strict_json(block)
            key = field(record, "id")
            by_id[key] = None if key in by_id else record
        files[path] = by_id
    record = files[path].get(checkpoint_id)
    require(record is not None, f"Expected exactly one checkpoint with this ID in {locator}")
    return path, record


def validate_checkpoint(record, project):
    for key in ("route", "candidate", "gap_id", "gap"):
        field(record, key)
    previous = record["previous"]
    require(previous is None or isinstance(previous, str), "previous must reference a checkpoint or be null")
    evidence = record["evidence"]
    require(isinstance(evidence, list), "evidence must be a list")
    kinds = set()
    for item in evidence:
        kind = field(item, "kind")
        require(kind in EVIDENCE_KINDS, f"Unknown evidence kind {kind}")
        field(item, "scope")
        evidence_span(item["source"], project)
        kinds.add(kind)

    effect = field(record, "effect")
    require(effect in ("unchanged", "narrowed", "closed", "refuted"), f"Unknown effect on the gap {effect}")
    if effect in ("narrowed", "closed"):
        require("gap_proof" in kinds, "Narrowing or closing a gap requires a proof for that step")
    if effect == "refuted":
        require(kinds & {"gap_refutation", "mechanism_refutation"}, "Cite evidence refuting the step or mechanism")
    if kinds & {"gap_refutation", "mechanism_refutation"}:
        require(effect == "refuted", "Mark a refuted inference as refuted. Use local_refutation for a single failed branch")
        require("gap_proof" not in kinds, "A proof and refutation are recorded for the same step. Check the scopes and quantifiers")
    require(not {"target_proof", "target_refutation"} <= kinds, "The proof and refutation conflict. Check their scopes first")

    next_step = record["next"]
    next_kind = field(next_step, "kind")
    require(next_kind in ("test", "repeat", "stop"), f"Unknown next step {next_kind}")
    field(next_step, "action")
    if next_kind == "test":
        require(normalized(field(next_step, "if_holds")) != normalized(field(next_step, "if_fails")), "The two outcomes must lead to different research decisions")
    if "difference" in next_step:
        field(next_step, "difference")
    if "restart" in record:
        field(record["restart"], "reason")
        if "condition" in record["restart"]:
            field(record["restart"], "condition")
        evidence_span(record["restart"]["source"], project)
    if "coverage" in record:
        for key in ("before", "added", "remaining"):
            field(record["coverage"], key)
        evidence_span(record["coverage"]["derivation"], project)
    if "fork" in record:
        require(previous is not None and next_kind == "test", "An independent branch needs a predecessor and a discriminating test")
        old = field(record["fork"], "old_premise")
        new = field(record["fork"], "new_mechanism")
        require(normalized(old) != normalized(new), "Explain how the new mechanism avoids the old premise")
        if "source" in record["fork"]:
            evidence_span(record["fork"]["source"], project)
        if "run_id" in record["fork"]:
            field(record["fork"], "run_id")
        require("restart" not in record, "Choose either a restart or an independent branch")
    if "transfer" in record:
        for key in ("source", "mapping", "limit"):
            field(record["transfer"], key)
    if record["review"] is not None:
        evidence_span(record["review"], project)
    return kinds


def checkpoint_history(locator, project):
    files = {}
    seen = set()
    history = []
    example_chain = None
    while locator is not None:
        try:
            path, record = load_checkpoint(locator, files, project)
            in_reference = project_reference(path, project)
            if example_chain is False and in_reference:
                # Keep the formal handoff readable; assess reports the boundary and withholds clearance.
                break
            in_examples = path.is_relative_to(BUNDLED_EXAMPLES) or project_example(path, project) or in_reference
            if example_chain is None:
                example_chain = in_examples
            else:
                require(in_examples == example_chain, "Keep example and project checkpoint histories separate")
            key = (path, field(record, "id"))
            require(key not in seen, "Cycle in previous references")
            seen.add(key)
            history.append((locator_key(locator, project), record, validate_checkpoint(record, project)))
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise ValueError(f"{locator} — {error}") from error
        locator = record["previous"]
    return list(reversed(history))


def route_decision(record, kinds, stalled, archived, settled):
    next_step = record["next"]
    next_kind = field(next_step, "kind")
    effect = field(record, "effect")
    if settled == "conflict" or (settled and effect in ("closed", "refuted") and settled != effect):
        return "Conflicting conclusions for this inference. Check both sources"
    if "mechanism_refutation" in kinds:
        return "Retire the refuted mechanism"
    if archived:
        return "Keep the strategy on hold until the restart condition is met"
    if stalled and next_kind == "repeat":
        return "Retire the stalled strategy"
    if kinds & {"target_proof", "target_refutation"}:
        return "Check the claim and its quantifiers against the original goal"
    if effect == "refuted":
        return "Stop relying on the refuted inference"
    if effect == "closed":
        return "The gap is reported closed. Check how the proof fits together"
    if settled:
        return "Recheck the earlier conclusion and grounds for reopening the step"
    if next_kind == "stop":
        return "End this round and record the evidence"
    if next_kind == "repeat":
        return "Continue only with a clearly bounded local investigation"
    if stalled and not next_step.get("difference"):
        return "Explain which decision this test can change"
    return "Continue testing the key inference"


def progress_credit(record, proofs, seen_sources, prior_gains, project):
    """Return the effect usable in the stall count, with the reason for a withheld gain."""
    effect = field(record, "effect")
    if effect not in ("narrowed", "closed"):
        return effect, [], None
    old_proofs = [used_at(span, seen_sources) for span in proofs]
    all_reused = bool(old_proofs) and all(old_proofs)
    coverage = record.get("coverage")
    if effect == "closed" and not all_reused and not coverage:
        return effect, [], None
    reasons = []
    if not coverage:
        reasons.append("State prior coverage, newly covered inputs, remaining cases and the source of the new argument")
        if all_reused:
            reasons.append("This proof was already recorded at " + ", ".join(sorted(set().union(*old_proofs))))
        return "unchanged", reasons, None
    added = normalized(field(coverage, "added"))
    if added in prior_gains or added == normalized(field(coverage, "before")):
        reasons.append("The reported gain duplicates existing coverage")
    derivation = evidence_span(coverage["derivation"], project)
    earlier = used_at(derivation, seen_sources)
    if earlier:
        reasons.append("The cited derivation reuses recorded text or a combination of earlier passages from " + ", ".join(earlier))
    if reasons:
        return "unchanged", reasons, None
    return effect, [], added


@fresh_read
def assess(locator, project):
    project = Path(project).expanduser().resolve()
    require(project.is_dir(), f"Cannot find checkpoint root {project}")
    archived = None
    settled_gaps = {}
    gap_sources = {}
    candidate_refutations = {}
    target_evidence = {}
    parked = {}
    seen_sources = []
    gains = {}
    history = checkpoint_history(locator, project)
    root_locator, first_record, _ = history[0]
    teaching_predecessor = first_record["previous"]
    root_path = project_file(root_locator.rpartition("#")[0], project)
    project_teaching = project_example(root_path, project) or project_reference(root_path, project)
    teaching = root_path.is_relative_to(BUNDLED_EXAMPLES) or project_teaching
    catalog = None if teaching else checkpoint_index(project)
    chain_hash = ""
    previous = None
    previous_effect = None
    weak_transition = None
    for loc, current, kinds in history:
        gap_id = field(current, "gap_id")
        # Freeze the authored record as is. Normalize labels only for interpretation.
        sources = [(item["kind"], evidence_span(item["source"], project)) for item in current["evidence"]]
        proofs = [span for kind, span in sources if kind.strip() == "gap_proof"]
        side_sources, side_gains = [], set()
        if catalog is not None and field(current, "effect") in ("narrowed", "closed"):
            side_sources, side_gains = parallel_uses(loc, current, project, catalog)
        effect, reasons, gain = progress_credit(current, proofs, seen_sources + side_sources,
                                                 side_gains.union(gains.get(gap_id, ())), project)
        if gain:
            gains.setdefault(gap_id, set()).add(gain)
        previous_open = previous is not None and previous_effect == "unchanged"
        same_gap = previous is not None and field(previous, "gap_id") == gap_id
        fork = "fork" in current
        if fork and previous is not None and not same_gap:
            require(normalized(field(previous, "gap")) != normalized(field(current, "gap")),
                    "Keep the same gap_id for the same inference. Renaming does not reset progress")
        fork_span = None
        if fork and current["fork"].get("source"):
            fork_span = evidence_span(current["fork"]["source"], project)
            if used_at(fork_span, seen_sources):
                reasons.append("The claimed independent run reuses earlier evidence. Inspect the original work")
        if fork and same_gap:
            require("difference" in current["next"], "A new approach to the same gap needs a different test")
        if previous is not None and not fork:
            require(same_gap or field(previous, "route") == field(current, "route"),
                    "Both the route and the gap differ from the predecessor. Check the link")
        if previous_open and "restart" not in current and not fork:
            if not same_gap and field(previous, "effect") in ("narrowed", "closed"):
                weak_transition = "The previous gain is still unconfirmed. Recheck the transition before changing the gap"
            else:
                require(same_gap, "Resolve or retain the identifier of the preceding open gap")
        stalled = previous_open and same_gap and effect == "unchanged"
        if fork and not same_gap:
            archived = parked.get(gap_id)
        prior_archive = archived
        if "restart" in current:
            cut_teaching_link = previous is None and teaching_predecessor
            require(cut_teaching_link or archived or gap_id in settled_gaps, "A restart must refer to a previous decision or archived strategy")
            restart_span = evidence_span(current["restart"]["source"], project)
            if cut_teaching_link:
                reasons.append("An example cannot establish that a real strategy was archived")
            elif archived == MISSING_RESTART and not str(current["restart"].get("condition") or "").strip():
                reasons.append("Add the missing restart.condition and cite current evidence")
            elif used_at(restart_span, seen_sources):
                reasons.append("The restart reuses previous evidence. Cite a new argument that meets the condition")
            else:
                archived = None
                if previous:
                    parked.pop(field(previous, "gap_id"), None)
                parked.pop(gap_id, None)
                settled_gaps.pop(gap_id, None)
                gap_sources.pop(gap_id, None)
        decision = route_decision(dict(current, effect=effect), kinds, stalled, archived, settled_gaps.get(gap_id))
        if decision in ("Retire the refuted mechanism", "Retire the stalled strategy"):
            archived = field(current["next"], "restart_if") if current["next"].get("restart_if") else MISSING_RESTART
            parked[gap_id] = archived
        if decision == "Conflicting conclusions for this inference. Check both sources":
            settled_gaps[gap_id] = "conflict"
        elif effect in ("closed", "refuted"):
            settled_gaps[gap_id] = effect
        for item in current["evidence"]:
            kind = field(item, "kind")
            if effect in ("closed", "refuted") and kind in ("gap_proof", "gap_refutation", "mechanism_refutation"):
                items = gap_sources.setdefault(gap_id, {}).setdefault(effect, [])
            elif kind == "candidate_refutation":
                items = candidate_refutations.setdefault(field(current, "candidate"), [])
            elif kind in ("target_proof", "target_refutation"):
                items = target_evidence.setdefault(kind, [])
            else:
                continue
            if item not in items:
                items.append(item)
        previous_action = previous["next"]["action"] if previous else None
        extras = []
        if current.get("coverage"):
            extras.append(evidence_span(current["coverage"]["derivation"], project))
        if current.get("restart"):
            extras.append(restart_span)
        if fork_span:
            extras.append(fork_span)
        material = [s for _, s in sources] + extras
        seen_sources.extend((s, loc) for s in material)
        if current["review"]:
            material.append(evidence_span(current["review"], project))
        previous_hash = chain_hash
        chain_hash = sha(json.dumps([previous_hash, loc, current, material], sort_keys=True, ensure_ascii=False))
        previous = current
        previous_effect = effect

    detached = []
    lineage_problem = False
    if not teaching:
        detached, others, unreadable = other_histories(history, catalog)
        if detached:
            reasons.append("Related evidence lies outside this chain. Check the actual predecessor or document a fork")
        elif others:
            reasons.append("Other baselines exist in this directory. Verify their origin or separate the projects")
            detached = others
        if unreadable:
            reasons.append("The history search is incomplete. Inspect " + ", ".join(unreadable[:5]))
        lineage_problem = bool(detached or unreadable)
    if teaching_predecessor:
        reasons.append(f"The predecessor points to the teaching example {teaching_predecessor}. Check the real project history before continuing")
        lineage_problem = True
    if weak_transition:
        reasons.append(weak_transition)
        lineage_problem = True
    if lineage_problem and effect in ("closed", "narrowed"):
        effect = "unchanged"
        stalled = previous_open and same_gap
    target_conflict = len(target_evidence) > 1
    if target_conflict:
        reasons.append("Conflicting claims about the original goal. Check the objects, quantifiers and sources")
    enforce_archive = archived and decision == "Retire the stalled strategy" and not target_conflict
    if reasons and (lineage_problem or not enforce_archive):
        decision = "Pause to check the history or the claimed progress"
        action = "review"
    elif kinds & {"target_proof", "target_refutation"}:
        action = "review"
    elif decision in ("Retire the refuted mechanism", "Retire the stalled strategy", "Keep the strategy on hold until the restart condition is met", "Stop relying on the refuted inference"):
        action = "redirect"
    elif decision in ("Continue testing the key inference", "Continue only with a clearly bounded local investigation"):
        if len(history) == 1 and effect == "unchanged" and decision == "Continue testing the key inference":
            decision = "Establish the baseline and run the discriminating test"
        action = "continue"
    elif decision == "End this round and record the evidence" or (effect == "closed" and field(current["next"], "kind") == "stop"):
        action = "stop"
    elif decision == "The gap is reported closed. Check how the proof fits together" and current["review"] and field(current["next"], "kind") == "test":
        action = "continue"
    else:
        action = "review"

    target_claim = None
    if "target_proof" in kinds:
        target_claim = "A general proof of the goal awaits review"
    elif "target_refutation" in kinds:
        target_claim = "A refutation of the goal awaits review"
    candidate_evidence = candidate_refutations.get(field(current, "candidate"), [])
    disputed = list(gap_sources[gap_id].values()) if settled_gaps.get(gap_id) == "conflict" else []
    if target_conflict:
        target_claim = "Conflicting target claims require review"
        disputed.extend(target_evidence.values())
    return {
        "checkpoint": locator,
        "decision": decision,
        "action": action,
        "review_reasons": reasons,
        "detached_history": detached,
        "example_predecessor": teaching_predecessor,
        "reported_effect": field(current, "effect"),
        "coverage": current.get("coverage"),
        "previous": history[-2][0] if len(history) > 1 else None,
        "previous_digest": previous_hash,
        "digest": chain_hash,
        "fork": current.get("fork"),
        "stalled": stalled,
        "candidate": field(current, "candidate"),
        "candidate_status": "A counterexample rules out this version for the stated bound" if candidate_evidence else None,
        "prior_candidate_refutations": [item for item in candidate_evidence if item not in current["evidence"]],
        "gap": field(current, "gap"),
        "effect": effect,
        "evidence_kinds": sorted(kinds),
        "evidence": current["evidence"],
        "disputed_evidence": [item for group in disputed for item in group if item not in current["evidence"]],
        "target_claim": target_claim,
        "review_status": "Review attached. Check its scope in the source" if current["review"] is not None else "Awaiting review",
        "review": current["review"],
        "previous_action": previous_action,
        "next": current["next"],
        "transfer": current.get("transfer"),
        "restart_condition": archived or prior_archive,
        "missing_restart_condition": (archived or prior_archive) == MISSING_RESTART,
        "restart": current.get("restart"),
    }


def location(source):
    first = source["line"]
    last = source.get("end_line", first)
    span = str(first) if first == last else f"{first}–{last}"
    return f"{source['file']} line {span}"


def print_plan(result):
    print(f"Recommendation   {result['decision']}")
    print(f"Action           {result['action']}")
    if result["reported_effect"] != result["effect"]:
        print(f"Reported effect  {result['reported_effect']} • credited as {result['effect']}")
    for reason in result["review_reasons"]:
        print(f"Check            {reason}")
    for other in result["detached_history"][:8]:
        print(f"Compare          {other}")
    if result["coverage"]:
        coverage = result["coverage"]
        print(f"Prior coverage   {coverage['before']}")
        print(f"New coverage     {coverage['added']}")
        print(f"Remaining        {coverage['remaining']}")
        print(f"Derivation       {location(coverage['derivation'])}")
    print(f"Candidate        {result['candidate']}")
    print(f"Key inference    {result['gap']}")
    if result["candidate_status"]:
        print(f"Version status   {result['candidate_status']}")
    print(f"Original goal    {result['target_claim'] or 'No new claim about the full goal. Retain its earlier status'}")
    print(f"Review           {result['review_status']}")
    if result["review"]:
        receipt = result["review"]
        print(f"Review location  {location(receipt)}")
    for label in ("evidence", "prior_candidate_refutations", "disputed_evidence"):
        for item in result[label]:
            print(f"{label.replace('_', ' ').capitalize():<17}{item['kind']}  {item['scope']} ({location(item['source'])})")
    if result["previous_action"]:
        print(f"Previous step    {result['previous_action']}")
    if result["transfer"]:
        transfer = result["transfer"]
        print(f"External source  {transfer['source']}")
        print(f"Mapping          {transfer['mapping']}")
        print(f"Transfer limit   {transfer['limit']}")
    step = result["next"]
    print(f"Next step        {step['action']}")
    for key, label in (("difference", "Difference"), ("if_holds", "If it holds"), ("if_fails", "If it fails")):
        if key in step:
            print(f"{label:<17}{step[key]}")
    if result["restart_condition"]:
        print(f"Reopen if        {result['restart_condition']}")
    if result["restart"]:
        restart = result["restart"]
        print(f"Restart basis    {restart['reason']} ({location(restart['source'])})")


# The first public release used these report keys. Input checkpoints are unchanged.
LEGACY_FIELDS = {
    "checkpoint": "检查点",
    "decision": "路线判定",
    "action": "建议动作",
    "review_reasons": "待核原因",
    "detached_history": "未接入的相关历史",
    "example_predecessor": "教学前序",
    "reported_effect": "申报的缺口影响",
    "coverage": "覆盖增量",
    "previous": "前序检查点",
    "previous_digest": "前序快照",
    "digest": "本次快照",
    "fork": "分支说明",
    "stalled": "两个连续检查点缺口未变",
    "candidate": "候选",
    "candidate_status": "冻结候选处置",
    "prior_candidate_refutations": "沿用的候选反证",
    "gap": "关键推导",
    "effect": "关键缺口影响",
    "evidence_kinds": "证据类型",
    "evidence": "本轮证据",
    "disputed_evidence": "前序争议证据",
    "target_claim": "原命题主张",
    "review_status": "独立核验",
    "review": "核验回执",
    "previous_action": "上一检查点拟做",
    "next": "本轮拟做",
    "transfer": "跨域借鉴",
    "restart_condition": "重启所据条件",
    "missing_restart_condition": "归档条件待补",
    "restart": "本轮重启依据"
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", help="project-relative file.md#id")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--brief", action="store_true", help="emit compact JSON without empty fields")
    mode.add_argument("--plan", action="store_true", help="show the decision, supporting evidence and next steps")
    parser.add_argument("--project-root", type=Path, required=True, help="directory containing the authorized Markdown history and evidence")
    parser.add_argument("--legacy-keys", action="store_true", help="emit v0.1.0 JSON field names")
    args = parser.parse_args()
    if args.legacy_keys and args.plan:
        parser.error("--legacy-keys only applies to JSON output")
    try:
        result = assess(args.checkpoint, args.project_root)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        parser.error(str(error))
    if args.legacy_keys:
        result = {LEGACY_FIELDS.get(key, key): value for key, value in result.items()}
    if args.plan:
        print_plan(result)
    elif args.brief:
        compact = {k: v for k, v in result.items() if v is not None and v != [] and v != ""}
        print(json.dumps(compact, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
