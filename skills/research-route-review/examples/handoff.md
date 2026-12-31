# 从每一对的见证到同一个见证

[证据](evidence.md)使用合成的日程。比较时留意被排除的是哪条推导。

## 先尝试最便宜的判据

```route-checkpoint
{
  "id": "baseline",
  "route": "确定共同可用时段",
  "candidate": "检查所有两两交集",
  "previous": null,
  "gap_id": "pairwise-suffices",
  "gap": "不同对的见证能否总是替换为同一个时段？",
  "effect": "unchanged",
  "evidence": [],
  "next": {
    "kind": "test",
    "action": "构造三门课，每对共享不同的一个时段。",
    "if_holds": "检查见证是否依赖可选时段的连续性。",
    "if_fails": "放弃把两两相交当作一般充分条件。"
  },
  "review": null
}
```

## 三门课给出反例

```route-checkpoint
{
  "id": "sets",
  "route": "确定共同可用时段",
  "candidate": "检查所有两两交集",
  "previous": "handoff.md#baseline",
  "gap_id": "pairwise-suffices",
  "gap": "不同对的见证能否总是替换为同一个时段？",
  "effect": "refuted",
  "evidence": [
    {"kind": "mechanism_refutation", "scope": "仅凭两两相交无法保证任意集合的公共交非空。", "source": {"file": "evidence.md", "line": 5}}
  ],
  "next": {
    "kind": "stop",
    "action": "停用无附加条件的推导。",
    "restart_if": "给出可以事先检查的集合结构，并证明能构造同一个见证。"
  },
  "review": null
}
```

## 在闭区间上找回构造

```route-checkpoint
{
  "id": "intervals",
  "route": "确定共同可用时段",
  "candidate": "取最晚左端点",
  "previous": "handoff.md#sets",
  "gap_id": "common-witness",
  "gap": "哪些有附加结构的集合族可以直接构造公共交点？",
  "restart": {"reason": "区间性可识别，最晚左端点给出共同见证。", "source": {"file": "evidence.md", "line": 7, "end_line": 9}},
  "effect": "narrowed",
  "coverage": {
    "before": "任意集合的无条件推导已经被反驳。",
    "added": "有限非空族中每个集合都是同一时间轴上的非空有界闭区间，任意两个相交。",
    "remaining": "不连续集合仍需其他结构或检验。",
    "derivation": {"file": "evidence.md", "line": 7, "end_line": 9}
  },
  "evidence": [
    {"kind": "gap_proof", "scope": "给出闭区间情形的一般构造。", "source": {"file": "evidence.md", "line": 9}}
  ],
  "next": {
    "kind": "test",
    "action": "让一门课的可用集合分成两个分离的区间，检查最晚左端点是否仍可用。",
    "if_holds": "比较哪些分段情形能沿用端点构造。",
    "if_fails": "保留单区间构造，另找处理分段的判据。"
  },
  "review": null
}
```
