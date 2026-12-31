# From one witness per pair to a shared witness

Read the [evidence](evidence.md). Which inference fails, and what can still be shown with a stronger hypothesis?

## Try a simple criterion

```route-checkpoint
{
  "id": "baseline",
  "route": "Find a common meeting time",
  "candidate": "Check every pair for an intersection",
  "previous": null,
  "gap_id": "pairwise-suffices",
  "gap": "Can the times chosen for different pairs always be replaced by one time?",
  "effect": "unchanged",
  "evidence": [],
  "next": {
    "kind": "test",
    "action": "Give three groups one distinct shared time per pair and check the full intersection.",
    "if_holds": "Examine whether the witness depends on continuous availability.",
    "if_fails": "Drop the general pairwise criterion."
  },
  "review": null
}
```

## Three groups refute the rule

```route-checkpoint
{
  "id": "sets",
  "route": "Find a common meeting time",
  "candidate": "Check every pair for an intersection",
  "previous": "handoff.md#baseline",
  "gap_id": "pairwise-suffices",
  "gap": "Can the times chosen for different pairs always be replaced by one time?",
  "effect": "refuted",
  "evidence": [
    {"kind": "mechanism_refutation", "scope": "Pairwise intersections do not imply a common point for arbitrary sets.", "source": {"file": "evidence.md", "line": 5}}
  ],
  "next": {
    "kind": "stop",
    "action": "Drop the unconditional inference.",
    "restart_if": "Identify a checkable family structure that comes with a proof and a common witness."
  },
  "review": null
}
```

## Recover a construction on closed intervals

```route-checkpoint
{
  "id": "intervals",
  "route": "Find a common meeting time",
  "candidate": "Take the latest start",
  "previous": "handoff.md#sets",
  "gap_id": "common-witness",
  "gap": "Which structured families admit a direct construction of a common point?",
  "restart": {"reason": "Interval structure can be checked and the latest start gives a witness.", "source": {"file": "evidence.md", "line": 7, "end_line": 9}},
  "effect": "narrowed",
  "coverage": {
    "before": "The unconditional inference for arbitrary sets was refuted.",
    "added": "A finite nonempty family of pairwise intersecting nonempty closed bounded intervals on a line.",
    "remaining": "Disconnected sets still require another condition or test.",
    "derivation": {"file": "evidence.md", "line": 7, "end_line": 9}
  },
  "evidence": [
    {"kind": "gap_proof", "scope": "The construction covers every family satisfying the interval hypothesis.", "source": {"file": "evidence.md", "line": 9}}
  ],
  "next": {
    "kind": "test",
    "action": "Allow one group to use two disjoint intervals and check whether the latest start still works.",
    "if_holds": "Find the split cases covered by the same construction.",
    "if_fails": "Keep the single-interval result and look for a different rule for split availability."
  },
  "review": null
}
```
