#!/usr/bin/env python3
"""核对研究路线的检查点及其历史，给出下一轮研究建议。"""

import argparse
import json
import sys
from pathlib import Path
from provenance import (
    blocks, fresh_read, read_checkpoint, checkpoint_index, evidence_span, locator_key, normalized,
    other_histories, parallel_uses, project_path, sha, strict_json, used_at,
)


SKILL_DIR = Path(__file__).resolve().parent.parent
BUNDLED_EXAMPLES = SKILL_DIR / "examples"
MISSING_RESTART = "归档时未给出重启条件；重启旧路线前须补明可检验条件和本轮证据"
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
    require(isinstance(record, dict), "每条记录须为 JSON 对象")
    value = record[key]
    require(isinstance(value, str) and value.strip(), f"{key} 须为非空文本")
    return value.strip()


def project_file(name, project):
    return project_path(name, project, require_file=True)


def project_reference(path, project):
    return path.is_relative_to(project / ".agents" / "skills" / "research-route-review" / "references")


def project_example(path, project):
    return path.is_relative_to(project / ".agents" / "skills" / "research-route-review" / "examples")


def load_checkpoint(locator, files, project):
    name, separator, checkpoint_id = locator.rpartition("#")
    require(Path(name).suffix.lower() in (".md", ".markdown"), "检查点须为 Markdown 文件")
    require(separator and name and checkpoint_id, "使用项目相对路径.md#检查点ID")
    path = project_file(name, project)
    if path not in files:
        by_id = {}
        for block in blocks(read_checkpoint(path)):
            record = strict_json(block)
            key = field(record, "id")
            by_id[key] = None if key in by_id else record
        files[path] = by_id
    record = files[path].get(checkpoint_id)
    require(record is not None, f"检查点须在该文件中恰好出现一次: {locator}")
    return path, record


def validate_checkpoint(record, project):
    for key in ("route", "candidate", "gap_id", "gap"):
        field(record, key)
    previous = record["previous"]
    require(previous is None or isinstance(previous, str), "previous 须为检查点引用或 null")
    evidence = record["evidence"]
    require(isinstance(evidence, list), "evidence 须为列表")
    kinds = set()
    for item in evidence:
        kind = field(item, "kind")
        require(kind in EVIDENCE_KINDS, f"未知证据类型: {kind}")
        field(item, "scope")
        evidence_span(item["source"], project)
        kinds.add(kind)

    effect = field(record, "effect")
    require(effect in ("unchanged", "narrowed", "closed", "refuted"), f"未知缺口影响: {effect}")
    if effect in ("narrowed", "closed"):
        require("gap_proof" in kinds, "声称缩小或闭合关键缺口时须引用对应证明")
    if effect == "refuted":
        require(kinds & {"gap_refutation", "mechanism_refutation"}, "须引用对应的关键推导或机制反证")
    if kinds & {"gap_refutation", "mechanism_refutation"}:
        require(effect == "refuted", "当前关键推导的反证须记作 refuted，局部出口失败可用 local_refutation")
        require("gap_proof" not in kinds, "同一关键推导同时有证明和反证，须核对量词与范围")
    require(not {"target_proof", "target_refutation"} <= kinds, "原命题的证明与反证主张冲突，须先核验")

    next_step = record["next"]
    next_kind = field(next_step, "kind")
    require(next_kind in ("test", "repeat", "stop"), f"未知下一步类型: {next_kind}")
    field(next_step, "action")
    if next_kind == "test":
        require(normalized(field(next_step, "if_holds")) != normalized(field(next_step, "if_fails")), "两种结果须对应不同的研究决策")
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
        require(previous is not None and next_kind == "test", "独立分支须接实际前序并给出能区分结果的检验")
        old = field(record["fork"], "old_premise")
        new = field(record["fork"], "new_mechanism")
        require(normalized(old) != normalized(new), "须指出新机制如何避开原前提")
        if "source" in record["fork"]:
            evidence_span(record["fork"]["source"], project)
        if "run_id" in record["fork"]:
            field(record["fork"], "run_id")
        require("restart" not in record, "分别说明重启旧机制或检验独立机制")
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
                require(in_examples == example_chain, "教学示例与实际研究应分别建立检查点历史")
            key = (path, field(record, "id"))
            require(key not in seen, "previous 形成循环")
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
        return "同一推导前后结论冲突，核对两份原件"
    if "mechanism_refutation" in kinds:
        return "归档已被反驳的机制"
    if archived:
        return "维持归档，先核对重启条件"
    if stalled and next_kind == "repeat":
        return "归档重复停滞的路线"
    if kinds & {"target_proof", "target_refutation"}:
        return "核验覆盖原目标的主张及其量词"
    if effect == "refuted":
        return "停用被反驳的关键推导"
    if effect == "closed":
        return "关键推导已报闭合，核对证明衔接"
    if settled:
        return "先核对这条推导的既有结论与重开依据"
    if next_kind == "stop":
        return "结束本轮并记录现有证据"
    if next_kind == "repeat":
        return "仅作有明确范围的局部探索"
    if stalled and not next_step.get("difference"):
        return "待说明本次检验会改变哪项决定"
    return "继续检验关键推导"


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
        reasons.append("需写出先前覆盖范围、本轮新增的原输入、剩余范围和新增推导的原件")
        if all_reused:
            reasons.append("引用的证明材料已经登记在 " + ", ".join(sorted(set().union(*old_proofs))))
        return "unchanged", reasons, None
    added = normalized(field(coverage, "added"))
    if added in prior_gains or added == normalized(field(coverage, "before")):
        reasons.append("本轮申报的覆盖增量与已有范围相同")
    derivation = evidence_span(coverage["derivation"], project)
    earlier = used_at(derivation, seen_sources)
    if earlier:
        reasons.append("所指新增推导复用了已登记原文、其行段组合或同文副本: " + ", ".join(earlier))
    if reasons:
        return "unchanged", reasons, None
    return effect, [], added


@fresh_read
def assess(locator, project):
    project = Path(project).expanduser().resolve()
    require(project.is_dir(), f"找不到检查点根目录: {project}")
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
                    "相同的关键推导应沿用原 gap_id，改名不重置停滞")
        fork_span = None
        if fork and current["fork"].get("source"):
            fork_span = evidence_span(current["fork"]["source"], project)
            if used_at(fork_span, seen_sources):
                reasons.append("独立分支的执行回执与已有证据重复，须核对新尝试的原件")
        if fork and same_gap:
            require("difference" in current["next"], "独立尝试仍面对同一缺口，须说明检验的区别")
        if previous is not None and not fork:
            require(same_gap or field(previous, "route") == field(current, "route"),
                    "上一检查点的路线和关键推导均不同，须核对历史引用")
        if previous_open and "restart" not in current and not fork:
            if not same_gap and field(previous, "effect") in ("narrowed", "closed"):
                weak_transition = "先前申报的增量尚未记入，不能据此换缺口。请核对该历史转折或登记真正独立的分支"
            else:
                require(same_gap, "须先核对上一未决缺口并沿用其标识")
        stalled = previous_open and same_gap and effect == "unchanged"
        if fork and not same_gap:
            archived = parked.get(gap_id)
        prior_archive = archived
        if "restart" in current:
            cut_teaching_link = previous is None and teaching_predecessor
            require(cut_teaching_link or archived or gap_id in settled_gaps, "restart 须对应既有归档或已处置的推导")
            restart_span = evidence_span(current["restart"]["source"], project)
            if cut_teaching_link:
                reasons.append("教学前序不能证明实际路线此前已经归档")
            elif archived == MISSING_RESTART and not str(current["restart"].get("condition") or "").strip():
                reasons.append("归档时缺少重启条件，须在 restart.condition 补充具体条件并引用本次证据")
            elif used_at(restart_span, seen_sources):
                reasons.append("重启所引证据已在前序使用，须单列满足重启条件的新推导")
            else:
                archived = None
                if previous:
                    parked.pop(field(previous, "gap_id"), None)
                parked.pop(gap_id, None)
                settled_gaps.pop(gap_id, None)
                gap_sources.pop(gap_id, None)
        decision = route_decision(dict(current, effect=effect), kinds, stalled, archived, settled_gaps.get(gap_id))
        if decision in ("归档已被反驳的机制", "归档重复停滞的路线"):
            archived = field(current["next"], "restart_if") if current["next"].get("restart_if") else MISSING_RESTART
            parked[gap_id] = archived
        if decision == "同一推导前后结论冲突，核对两份原件":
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
            reasons.append("项目中有未接入本链的相同缺口、路线或证据，请核对实际前序或显式记录独立分支")
        elif others:
            reasons.append("项目已有其他基线。全新命名无法单凭文字证实独立，请核对来源并分别指定各研究目录")
            detached = others
        if unreadable:
            reasons.append("项目历史检索不完整，请核对 " + ", ".join(unreadable[:5]))
        lineage_problem = bool(detached or unreadable)
    if teaching_predecessor:
        reasons.append(f"前序指向技能教学回放 {teaching_predecessor}；累计时已截断，请核对实际研究交接")
        lineage_problem = True
    if weak_transition:
        reasons.append(weak_transition)
        lineage_problem = True
    if lineage_problem and effect in ("closed", "narrowed"):
        effect = "unchanged"
        stalled = previous_open and same_gap
    target_conflict = len(target_evidence) > 1
    if target_conflict:
        reasons.append("历史中原命题的证明与反证主张冲突，须先核对原件、对象和量词")
    enforce_archive = archived and decision == "归档重复停滞的路线" and not target_conflict
    if reasons and (lineage_problem or not enforce_archive):
        decision = "暂缓续做，核对历史或证据增量"
        action = "review"
    elif kinds & {"target_proof", "target_refutation"}:
        action = "review"
    elif decision in ("归档已被反驳的机制", "归档重复停滞的路线", "维持归档，先核对重启条件", "停用被反驳的关键推导"):
        action = "redirect"
    elif decision in ("继续检验关键推导", "仅作有明确范围的局部探索"):
        if len(history) == 1 and effect == "unchanged" and decision == "继续检验关键推导":
            decision = "首次记录，执行区分性检验"
        action = "continue"
    elif decision == "结束本轮并记录现有证据" or (effect == "closed" and field(current["next"], "kind") == "stop"):
        action = "stop"
    elif decision == "关键推导已报闭合，核对证明衔接" and current["review"] and field(current["next"], "kind") == "test":
        action = "continue"
    else:
        action = "review"

    target_claim = None
    if "target_proof" in kinds:
        target_claim = "原命题的通用证明待核对"
    elif "target_refutation" in kinds:
        target_claim = "原命题的反证待核对"
    candidate_evidence = candidate_refutations.get(field(current, "candidate"), [])
    disputed = list(gap_sources[gap_id].values()) if settled_gaps.get(gap_id) == "conflict" else []
    if target_conflict:
        target_claim = "原命题主张冲突，待核验"
        disputed.extend(target_evidence.values())
    return {
        "检查点": locator,
        "路线判定": decision,
        "建议动作": action,
        "待核原因": reasons,
        "未接入的相关历史": detached,
        "教学前序": teaching_predecessor,
        "申报的缺口影响": field(current, "effect"),
        "覆盖增量": current.get("coverage"),
        "前序检查点": history[-2][0] if len(history) > 1 else None,
        "前序快照": previous_hash,
        "本次快照": chain_hash,
        "分支说明": current.get("fork"),
        "两个连续检查点缺口未变": stalled,
        "候选": field(current, "candidate"),
        "冻结候选处置": "有反证，停止用该版本证明被反驳的界" if candidate_evidence else None,
        "沿用的候选反证": [item for item in candidate_evidence if item not in current["evidence"]],
        "关键推导": field(current, "gap"),
        "关键缺口影响": effect,
        "证据类型": sorted(kinds),
        "本轮证据": current["evidence"],
        "前序争议证据": [item for group in disputed for item in group if item not in current["evidence"]],
        "原命题主张": target_claim,
        "独立核验": "附回执，核对范围见原件" if current["review"] is not None else "待核验",
        "核验回执": current["review"],
        "上一检查点拟做": previous_action,
        "本轮拟做": current["next"],
        "跨域借鉴": current.get("transfer"),
        "重启所据条件": archived or prior_archive,
        "归档条件待补": (archived or prior_archive) == MISSING_RESTART,
        "本轮重启依据": current.get("restart"),
    }


def location(source):
    first = source["line"]
    last = source.get("end_line", first)
    span = str(first) if first == last else f"{first}–{last}"
    return f"{source['file']} 第 {span} 行"


def print_plan(result):
    print(f"路线建议　{result['路线判定']}")
    print(f"建议动作　{result['建议动作']}")
    if result["申报的缺口影响"] != result["关键缺口影响"]:
        print(f"缺口影响　申报 {result['申报的缺口影响']}，累计按 {result['关键缺口影响']}")
    for reason in result["待核原因"]:
        print(f"待核　{reason}")
    for other in result["未接入的相关历史"][:8]:
        print(f"待比对的记录　{other}")
    if result["覆盖增量"]:
        coverage = result["覆盖增量"]
        print(f"先前覆盖　{coverage['before']}")
        print(f"已申报的新范围　{coverage['added']}")
        print(f"剩余范围　{coverage['remaining']}")
        print(f"新增推导　{location(coverage['derivation'])}")
    print(f"审查对象　{result['候选']}")
    print(f"关键推导　{result['关键推导']}")
    if result["冻结候选处置"]:
        print(f"冻结候选　{result['冻结候选处置']}")
    print(f"原命题　{result['原命题主张'] or '本检查点未提出覆盖原目标的证明或反证，沿用实际交接的状态'}")
    print(f"独立核验　{result['独立核验']}")
    if result["核验回执"]:
        receipt = result["核验回执"]
        print(f"回执位置　{location(receipt)}")
    for label in ("本轮证据", "沿用的候选反证", "前序争议证据"):
        for item in result[label]:
            print(f"{label}　{item['kind']}　{item['scope']} （{location(item['source'])}）")
    if result["上一检查点拟做"]:
        print(f"上轮拟做　{result['上一检查点拟做']}")
    if result["跨域借鉴"]:
        transfer = result["跨域借鉴"]
        print(f"外部来源　{transfer['source']}")
        print(f"结构对应　{transfer['mapping']}")
        print(f"移植边界　{transfer['limit']}")
    step = result["本轮拟做"]
    print(f"本轮拟做　{step['action']}")
    for key, label in (("difference", "本次区别"), ("if_holds", "成立后"), ("if_fails", "失败后")):
        if key in step:
            print(f"{label}　{step[key]}")
    if result["重启所据条件"]:
        print(f"重启条件　{result['重启所据条件']}")
    if result["本轮重启依据"]:
        restart = result["本轮重启依据"]
        print(f"重启待核　{restart['reason']} （{location(restart['source'])}）")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", help="项目相对路径.md#检查点ID")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--brief", action="store_true", help="紧凑 JSON，略去空字段，保留决定、条件与证据")
    mode.add_argument("--plan", action="store_true", help="显示便于交接的路线建议、下一步和决策分支")
    parser.add_argument("--project-root", type=Path, required=True, help="允许读取检查点、证据和其他 Markdown 记录的目录")
    args = parser.parse_args()
    try:
        result = assess(args.checkpoint, args.project_root)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        parser.error(str(error))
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
