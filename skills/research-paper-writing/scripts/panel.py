"""Read-only scoring of one supplied review or a panel of paired reviews. No automatic manuscript grading."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from decimal import Decimal
from fractions import Fraction as F
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from papercheck import Inputs, decode, encode, nonempty, require, unique_list, valid_id

SCHEMA = "paper-panel/v1"


def number(x):
    value = F(x)
    # Integer arithmetic even for the final rounding at a half-cent boundary.
    n = (2 * abs(value.numerator) * 100 + value.denominator) // (2 * value.denominator)
    label = ("-" if value < 0 and n else "") + f"{n // 100}.{n % 100:02}"
    return {"exact": str(value), "display": label}


def mean(xs):
    return sum(xs, F(0)) / len(xs)


def configuration(rule):
    require(isinstance(rule, dict) and valid_id(rule.get("id")), "missing rubric ID")
    a = rule["aggregation"]
    items = rule["items"]
    require(
        isinstance(a, dict) and isinstance(items, list) and 1 <= len(items) <= 200, "invalid rubric"
    )
    limits = {
        "paper_count": (2, 12),
        "reviewer_count": (1, 64),
        "total_weight": (1, 10000),
        "min_weight": (1, 10000),
        "spread_review": (1, 4),
        "strict_votes_against_each": (1, 64),
        "opposing_votes_review": (1, 64),
    }
    for key, (lo, hi) in limits.items():
        require(type(a[key]) is int and lo <= a[key] <= hi, "invalid aggregation parameter " + key)
    require(
        a["min_weight"] <= a["total_weight"]
        and a["strict_votes_against_each"] <= a["reviewer_count"]
        and a["opposing_votes_review"] <= a["reviewer_count"],
        "impossible threshold",
    )
    require(
        a["raw_scores"] == [0, 1, 2, 3, 4] and all(type(v) is int for v in a["raw_scores"]), "use 0..4"
    )
    for k, cap in (("stable_item_margin", 4), ("stable_total_margin", 100)):
        require(type(a[k]) in (int, float, Decimal) and 0 < a[k] <= cap, "invalid stability margin")
        if isinstance(a[k], Decimal):
            require(a[k].as_tuple().exponent >= -64, "overprecise margin")
    # No interpretation of custom expressions or post-hoc grading rules.
    for k, want in {
        "single_total": "25*sum(w_i*x_i)/sum(w_i)",
        "paper_total": "mean(single_total)",
        "item_mean": "sum(x_i)/" + str(a["reviewer_count"]),
        "rounding": "half_up_2_at_display_only",
    }.items():
        require(a.get(k, want) == want, "unsupported scoring rule " + k)
    require(
        a.get("common_support", "intersection")
        in ("intersection", f"intersection_across_{a['reviewer_count'] * a['paper_count']}_reviews"),
        "unsupported support rule",
    )
    w = {}
    for item in items:
        k = item["id"]
        require(
            valid_id(k) and k not in w and type(item["weight"]) is int and item["weight"] > 0,
            "invalid or duplicate criterion",
        )
        w[k] = item["weight"]
    require(
        sum(w.values()) == a["total_weight"]
        and unique_list(a["required_items"])
        and set(a["required_items"]) <= set(w),
        "weights or required items differ",
    )
    if "groups" in rule:
        weights = Counter()
        for item in items:
            require(valid_id(item["group"]), "missing group ID")
            weights[item["group"]] += item["weight"]
        groups = rule["groups"]
        require(
            isinstance(groups, list)
            and len(groups) == len(weights)
            and all(type(g["weight"]) is int for g in groups)
            and {g["id"]: g["weight"] for g in groups} == dict(weights),
            "group totals differ",
        )
    return a, w


def unpack(rule, votes, *, single=False):
    a, w = configuration(rule)
    expected_readers = 1 if single else a["reviewer_count"]
    expected_papers = 1 if single else a["paper_count"]
    require(len(votes) == expected_readers, "incomplete panel or unexpected number of reviews")
    grid = {}
    orders = {}
    issues = []
    missing = {}
    papers = None
    for vote in votes:
        require(vote.get("mode", "paired") == ("single" if single else "paired"),
                "use the original review mode")
        j = vote["reviewer"]
        order = vote["order"]
        require(
            valid_id(j) and j not in orders and vote["rubric"] == rule["id"],
            "duplicate reviewer or wrong rubric",
        )
        require(
            unique_list(order)
            and len(order) == expected_papers
            and isinstance(vote["papers"], list)
            and [p["id"] for p in vote["papers"]] == order,
            "inconsistent reading order",
        )
        require(
            vote.get("corrections", []) == [],
            "unresolved correction trail: verify and freeze a new input set",
        )
        if papers is None:
            papers = sorted(order)
        require(papers == sorted(order), "different version sets")
        orders[j] = order
        for p in vote["papers"]:
            name = p["id"]
            require(
                p["status"] == "complete" and nonempty(p["claim"]) and nonempty(p["coverage"]),
                "incomplete reading",
            )
            require(
                isinstance(p["items"], dict) and p["items"].keys() == w.keys(),
                "missing or extra criterion",
            )
            for k, row in p["items"].items():
                x = row["score"]
                require(
                    x is None or (type(x) is int and 0 <= x <= 4),
                    "score must be an integer 0..4 or null",
                )
                require(
                    all(nonempty(row.get(field)) for field in ("loc", "why", "edit")),
                    "missing location, reason or action",
                )
                if x is None:
                    missing.setdefault(k, []).append([j, name])
                grid[j, name, k] = x
            seen = set()
            require(isinstance(p["issues"], list), "issues must be a list")
            for entry in p["issues"]:
                require(
                    valid_id(entry["key"])
                    and entry["key"] not in seen
                    and entry["item"] in w
                    and entry["level"] in ("X", "G", "Q")
                    and entry["scope"] in ("main", "local", "unclear")
                    and all(nonempty(entry[f]) for f in ("loc", "argument")),
                    "invalid or duplicate issue",
                )
                seen.add(entry["key"])
                issues.append(
                    {
                        "reviewer": j,
                        "paper": name,
                        **{k: entry[k] for k in ("key", "level", "item", "scope", "loc")},
                    }
                )
    return a, w, sorted(orders), orders, papers, grid, issues, missing


def summarize(matrix, a, margin):
    averages = {p: mean(v) for p, v in matrix.items()}
    contenders = set(matrix)
    comparisons = []
    for left, right in combinations(sorted(matrix), 2):
        ds = [x - y for x, y in zip(matrix[left], matrix[right], strict=True)]
        wins = sum(x > 0 for x in ds)
        losses = sum(x < 0 for x in ds)
        gap = mean(ds)
        bound = F(str(a[margin]))
        needed = a["strict_votes_against_each"]
        if gap < bound or wins < needed:
            contenders.discard(left)
        if -gap < bound or losses < needed:
            contenders.discard(right)
        comparisons.append(
            {
                "left": left,
                "right": right,
                "gap": number(gap),
                "wins": wins,
                "losses": losses,
                "ties": len(ds) - wins - losses,
                "split": min(wins, losses) >= a["opposing_votes_review"],
                "deltas": [str(x) for x in ds],
            }
        )
    return {
        "by_reader": {p: [str(x) for x in v] for p, v in matrix.items()},
        "means": {p: number(value) for p, value in averages.items()},
        "highest": sorted(p for p in averages if averages[p] == max(averages.values())),
        "meets_margin_and_votes": sorted(contenders),
        "pairs": comparisons,
    }


def weighted_total(weights, grid, reader, paper, keys):
    return F(25 * sum(weights[k] * grid[reader, paper, k] for k in keys),
             sum(weights[k] for k in keys))


def aggregate(rule, votes, *, single=False):
    a, w, readers, orders, papers, grid, issues, missing = unpack(rule, votes, single=single)
    common = [k for k in w if k not in missing]
    omitted_keys = sorted(set(a["required_items"]) - set(common))
    weight = sum(w[k] for k in common)
    comparable = weight >= a["min_weight"] and not omitted_keys
    if single:
        # There are no opponents, margins, panel votes or rankings for one reading.
        reader, paper = readers[0], papers[0]
        scores = {k: grid[reader, paper, k] for k in w}
        totals = None
        if comparable:
            totals = {"score": number(weighted_total(w, grid, reader, paper, common))}
        return {
            "schema": "paper-single/v1",
            "mode": "single",
            "rubric": rule["id"],
            "reviewer": reader,
            "paper": paper,
            "scores": scores,
            "common_weight": weight,
            "total_weight": a["total_weight"],
            "omitted": sorted(missing),
            "missing_required": omitted_keys,
            "totals": totals,
            "issues": issues,
            "adjudication_required": bool(issues),
            "limits": "One supplied reading. Resolve objections separately. No ranking or proof verdict.",
        }

    def row(item):
        data = {p: [grid[j, p, item] for j in readers] for p in papers}
        table = summarize(data, a, "stable_item_margin")
        table["weight"] = w[item]
        table["wide_spread"] = [
            p for p, vals in data.items() if max(vals) - min(vals) >= a["spread_review"]
        ]
        return table

    items = {k: row(k) for k in common}
    sums = None
    if comparable:
        matrix = {
            p: [weighted_total(w, grid, j, p, common) for j in readers]
            for p in papers
        }
        sums = summarize(matrix, a, "stable_total_margin")
    positions = {
        p: [sum(orders[j][i] == p for j in readers) for i in range(len(papers))] for p in papers
    }
    return {
        "schema": SCHEMA,
        "rubric": rule["id"],
        "reviewers": readers,
        "versions": papers,
        "raw_count": len(grid),
        "distribution": dict(sorted(Counter(str(x) for x in grid.values()).items())),
        "common_weight": weight,
        "omitted": missing,
        "missing_required": omitted_keys,
        "items": items,
        "totals": sums,
        "positions": positions,
        "distinct_orders": len(set(map(tuple, orders.values()))),
        "issues": issues,
        "issue_levels": dict(Counter(x["level"] for x in issues)),
        "adjudication_required": bool(issues),
        "disputed_items": [
            k for k, v in items.items() if v["wide_spread"] or any(x["split"] for x in v["pairs"])
        ],
        "limits": "Arithmetic only. Check evidence and unresolved objections separately. Scores never transfer to a revision.",
    }


def blank(rule, reviewer, order, rule_hash, paper_hashes, *, single=False):
    a, w = configuration(rule)
    require(
        valid_id(reviewer) and unique_list(order) and len(order) == (1 if single else a["paper_count"]),
        "provide one reviewer and every distinct paper ID in reading order",
    )
    return {
        **({"mode": "single"} if single else {}),
        "rubric": rule["id"],
        "rubric_sha256": rule_hash,
        "papers_sha256": paper_hashes,
        "reviewer": reviewer,
        "order": order,
        "papers": [
            {
                "id": name,
                "status": "incomplete",
                "coverage": "",
                "claim": "",
                "issues": [],
                "items": {k: {"score": None, "loc": "", "why": "", "edit": ""} for k in w},
            }
            for name in order
        ],
        "fusion": [],
        "corrections": [],
    }


def evaluate(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--root", type=Path, default=Path.cwd())
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--rubric", help="rubric JSON inside the chosen root")
    source.add_argument("--standard", action="store_true", help="use the bundled 27-item algorithm rubric")
    source.add_argument("--math-standard", action="store_true", help="use the bundled 15-item proof rubric")
    p.add_argument("--single", action="store_true",
                   help="one reading of one paper, with no rankings or panel comparisons")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--vote", action="append", help="one completed JSON ballot per reader")
    mode.add_argument("--template", metavar="REVIEWER", help="print an unfilled ballot")
    p.add_argument("--order", nargs="+", help="ordered paper IDs, for a blank ballot only")
    p.add_argument("--pin", help="input hashes and declared revision identities")
    p.add_argument(
        "--paper", action="append", required=True, help="ID=local-file for each exact reading copy"
    )
    p.add_argument(
        "--legacy-unbound",
        action="store_true",
        help="historical ballots lacking both hashes, requires independent --pin",
    )
    a = p.parse_args(argv)
    data = Inputs(a.root)
    if a.single:
        require(len(a.paper) == 1 and not a.legacy_unbound, "single mode needs one bound manuscript")
    if a.standard or a.math_standard:
        require(not a.pin, "use a local --rubric copy when pinning the entire input set")
        rule_inputs = Inputs(Path(__file__).resolve().parents[1])
        rule_path = "assets/panel-math.json" if a.math_standard else "assets/panel.json"
    else:
        rule_inputs, rule_path = data, a.rubric
    rule = decode(rule_inputs.read(rule_path, "rubric"), parse_float=Decimal)
    rule_hash = rule_inputs.files[rule_path]["sha256"]
    papers = {}
    for binding in a.paper:
        ident, sep, filename = binding.partition("=")
        require(sep and valid_id(ident) and ident not in papers and filename, "bad paper assignment")
        src = data.read(filename, "pdf" if filename.lower().endswith(".pdf") else "tex")
        require(src is None or nonempty(src), "empty reading copy")
        papers[ident] = data.files[filename]["sha256"]
    require(len(set(papers.values())) == len(papers), "duplicate manuscript bytes")
    if a.template is not None:
        if a.single and a.order is None:
            a.order = list(papers)
        require(
            not a.pin
            and not a.legacy_unbound
            and unique_list(a.order)
            and set(a.order) == papers.keys(),
            "provide the reading order and exactly the matching manuscripts",
        )
        if a.standard or a.math_standard:
            rule_inputs.finish()
        data.finish()
        return blank(rule, a.template, a.order, rule_hash, papers, single=a.single)
    require(not a.order, "--order is only for issuing templates")
    votes = [decode(data.read(v, "vote")) for v in a.vote]
    if a.legacy_unbound:
        require(
            a.pin and all(not ({"rubric_sha256", "papers_sha256"} & v.keys()) for v in votes),
            "legacy mode requires a pin and uniformly unbound historical ballots",
        )
    else:
        require(
            all(
                v.get("rubric_sha256") == rule_hash and v.get("papers_sha256") == papers for v in votes
            ),
            "unbound ballot, changed rubric or different manuscript bytes",
        )
    result = aggregate(rule, votes, single=a.single)
    names = {result["paper"]} if a.single else set(result["versions"])
    require(papers.keys() == names, "paper IDs differ from ballots")
    files = {k: v["sha256"] for k, v in data.files.items() if v["role"] in ("rubric", "vote")}
    result.update(
        checked_input_pin=False,
        checked_paper_bytes=True,
        checked_ballot_bindings=not a.legacy_unbound,
        papers_sha256=papers,
        rubric_sha256=rule_hash,
    )
    if a.legacy_unbound:
        result["limits"] = (
            "Legacy replay only. No ballot-level rubric or manuscript binding. Verify original records separately. "
            + result["limits"]
        )
    if a.pin:
        pin = decode(data.read(a.pin, "pin"))
        require(
            pin == {"files": files, "papers": papers},
            "rubric, ballot or manuscript differs from frozen inputs",
        )
        result["checked_input_pin"] = True
        result["pin_sha256"] = data.files[a.pin]["sha256"]
    if a.standard or a.math_standard:
        rule_inputs.finish()
        result["bundled_rubric"] = rule_path
    result["files"] = files
    data.finish()
    return result


if __name__ == "__main__":
    try:
        report = evaluate()
        sys.stdout.buffer.write(encode(report))
        raise SystemExit(1 if "totals" in report and report["totals"] is None else 0)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        OverflowError,
    ) as error:
        reason = (
            str(error)
            if isinstance(error, ValueError) and not isinstance(error, UnicodeError)
            else type(error).__name__
        )
        print("Invalid panel:", reason[:170], file=sys.stderr)
        raise SystemExit(2)
