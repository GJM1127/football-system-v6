# -*- coding: utf-8 -*-
"""把结构化情报 + 市场层 λ 写成 A/B 日志，并展示新架构对本轮 16 场的影响"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")

import intel
from model3_head import dc_matrix, probs

items = json.load(open(os.path.join(HERE, "intel_items.json"), encoding="utf-8"))
mo = {r["no"]: r for r in json.load(open(os.path.join(HERE, "model_out.json"), encoding="utf-8"))}

entries = []
for it in items:
    r = mo[it["no"]]
    entries.append(dict(no=it["no"], fid=it["fid"], date=it["date"], league=it["league"],
                        home=it["home"], away=it["away"],
                        lh_m=r["lh_m"], la_m=r["la_m"], items=it["items"]))
n = intel.log_add(entries)
print("A/B 日志新增 %d 条（累计 %d 条）" % (n, len(intel._load())))
print()

NAMES = ["主胜", "平", "客胜"]


def P(p):
    return "/".join("%.1f" % (x * 100) for x in p)


print("新架构下的概率（基本面层已归零，情报层直接作用在市场 λ 上）")
print("=" * 108)
print("%-8s %-22s %-16s %-22s %-22s %-6s" %
      ("场次", "对阵", "情报乘数(主攻/主防/客攻/客防)", "κ=0 不用情报", "κ=0.5 用情报", "方向"))
print("-" * 108)
changed = []
for e in entries:
    agg = intel.aggregate(e["items"])
    lh0, la0 = e["lh_m"], e["la_m"]
    lh1, la1 = intel.apply_intel(lh0, la0, agg, intel.KAPPA0)
    p0 = probs(dc_matrix(lh0, la0))
    p1 = probs(dc_matrix(lh1, la1))
    d0 = NAMES[p0.index(max(p0))]
    d1 = NAMES[p1.index(max(p1))]
    mult = "%.2f/%.2f/%.2f/%.2f" % (agg["att_h"], agg["def_h"], agg["att_a"], agg["def_a"])
    flag = "" if d0 == d1 else "  ★改向"
    if d0 != d1:
        changed.append((e["no"], d0, d1))
    print("%-8s %-22s %-16s %-22s %-22s %-6s%s" %
          (e["no"], "%s vs %s" % (e["home"], e["away"]), mult,
           "%s %s" % (P(p0), d0), "%s %s" % (P(p1), d1), "", flag))

print()
if changed:
    print("方向发生改变：")
    for no, a, b in changed:
        print("  %s  %s → %s" % (no, a, b))
else:
    print("16 场方向全部不变")

print()
print("与已交付预测表的对比（已交付 = 基本面35% + 手工乘数；新 = 纯市场 + 规则情报 κ=0.5）")
print("=" * 108)
print("%-8s %-22s %-26s %-26s %-8s" % ("场次", "对阵", "已交付 主/平/客 方向", "新架构 主/平/客 方向", "变化"))
print("-" * 108)
for e in entries:
    r = mo[e["no"]]
    old = [r["H"], r["D"], r["A"]]
    agg = intel.aggregate(e["items"])
    lh1, la1 = intel.apply_intel(e["lh_m"], e["la_m"], agg, intel.KAPPA0)
    new = probs(dc_matrix(lh1, la1))
    od = NAMES[old.index(max(old))]
    nd = NAMES[new.index(max(new))]
    print("%-8s %-22s %-26s %-26s %-8s" %
          (e["no"], "%s vs %s" % (e["home"], e["away"]),
           "%s %s" % (P(old), od), "%s %s" % (P(new), nd),
           "★改向" if od != nd else ""))
