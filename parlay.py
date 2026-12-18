# -*- coding: utf-8 -*-
"""二串一挑选器

竞彩胜平负/让球胜平负禁单关，最低只能打二串一，所以这是每轮必须的输出。

数学前提（务必先看）
--------------------
竞彩官方赔率过水平均 1.139，即单注返奖率 87.8%。
串关赔率 = 各关赔率连乘，期望回报 = ∏(p_i × odds_i)。
两关串关的期望回报 ≈ 0.878² = 0.771，即【每注先天亏约 22.9%】。
串关把抽水按关数放大——两串一的抽水是单关的近两倍。

因此本脚本的定位是：在"必须打二串一"的前提下，挑出概率最高的组合，
并如实报告预期盈亏。**它不能把负期望变成正期望。**
"""
import json, os, sys, itertools, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")

import intel
import jc_date
from model3_head import dc_matrix, probs

NAMES = ["主胜", "平", "客胜"]

CN_WEEK = {"周一": 0, "周二": 1, "周三": 2, "周四": 3, "周五": 4, "周六": 5, "周日": 6}


def kickoff_dt(o):
    """由 jc_official.json 的 date + time 还原开球时间（北京时间）。"""
    d = (o.get("date") or "").strip()
    t = (o.get("time") or "").strip()
    if not d or not t:
        return None
    try:
        return datetime.datetime.strptime("%s %s" % (d, t[:8]), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def load_round(only_unplayed=True, issue_date=None):
    """读取本轮可打场次。

    硬性规则 2：**已开赛的比赛不预测**。二串一是给用户实际去打的，
    混入已开赛/已完场的场次会直接给出无法执行的推荐。
    only_unplayed=True 时按开球时间剔除已开赛场次。
    issue_date 指定时只保留该期号日的场次。
    """
    jc = json.load(open(os.path.join(HERE, "jc_official.json"), encoding="utf-8"))
    log = {r["no"]: r for r in intel._load()}
    now = datetime.datetime.now()
    legs, skipped_started, skipped_issue = [], [], []
    for no, o in jc.items():
        if not o.get("has_had"):
            continue
        had = o.get("had") or {}
        try:
            odds = [float(had["h"]), float(had["d"]), float(had["a"])]
        except (KeyError, TypeError, ValueError):
            continue
        if no not in log:
            continue

        kt = kickoff_dt(o)
        if only_unplayed and kt is not None and kt <= now:
            skipped_started.append((no, kt))
            continue

        if issue_date:
            yr = kt.year if kt else now.year
            if jc_date.issue_date(no, kt.strftime("%m-%d %H:%M") if kt else "", yr) != issue_date:
                skipped_issue.append(no)
                continue

        p = log[no]["p_intel"]          # 新架构 κ=0.5
        legs.append(dict(no=no, home=o["home"], away=o["away"], league=o["league"],
                         time=o.get("time"), kickoff=kt, odds=odds, p=p,
                         pick=NAMES[p.index(max(p))], pp=max(p),
                         overround=sum(1.0 / x for x in odds)))
    load_round.skipped_started = sorted(skipped_started, key=lambda x: x[1])
    load_round.skipped_issue = sorted(skipped_issue)
    return legs


def main():
    only_unplayed = "--all" not in sys.argv
    issue = None
    for a in sys.argv[1:]:
        if a.startswith("--issue="):
            issue = a.split("=", 1)[1]
    legs = load_round(only_unplayed=only_unplayed, issue_date=issue)
    if not legs:
        print("本轮无可用场次（需要先跑 intel_build.py 生成日志）")
        return
    if only_unplayed and load_round.skipped_started:
        print("【已剔除已开赛/已完赛场次 %d 场（硬性规则 2：不预测已开赛比赛）】"
              % len(load_round.skipped_started))
        for no, kt in load_round.skipped_started:
            print("    %s  开球 %s  —— 剔除" % (no, kt.strftime("%m-%d %H:%M")))
        print()
    if issue:
        print("【期号日过滤：%s】" % issue)
        print()
    print("可打胜平负的场次：%d 场" % len(legs))
    ov = [l["overround"] for l in legs]
    print("竞彩官方赔率过水：均值 %.3f（返奖率 %.1f%%）"
          % (sum(ov) / len(ov), 100.0 / (sum(ov) / len(ov))))
    print()

    print("=" * 100)
    print("单关候选（按模型概率排序）")
    print("=" * 100)
    print("%-4s %-8s %-24s %-8s %-18s %-7s %-8s" %
          ("序", "场次", "对阵", "方向", "模型概率", "赔率", "单关EV"))
    print("-" * 100)
    for i, l in enumerate(sorted(legs, key=lambda x: -x["pp"]), 1):
        idx = NAMES.index(l["pick"])
        ev = l["p"][idx] * l["odds"][idx] - 1
        print("%-4d %-8s %-24s %-8s %-18s %-7.2f %+7.1f%%" %
              (i, l["no"], "%s vs %s" % (l["home"], l["away"]), l["pick"],
               "%.1f%%" % (l["pp"] * 100), l["odds"][idx], ev * 100))
    print()

    combos = []
    for a, b in itertools.combinations(legs, 2):
        ia, ib = NAMES.index(a["pick"]), NAMES.index(b["pick"])
        pc = a["p"][ia] * b["p"][ib]
        oc = a["odds"][ia] * b["odds"][ib]
        combos.append(dict(a=a, b=b, pc=pc, oc=oc, ev=pc * oc - 1))
    print("=" * 100)
    print("二串一候选 · 按组合概率排序（最高概率的那注）")
    print("=" * 100)
    print("%-4s %-34s %-34s %-9s %-8s %-8s" %
          ("序", "第一关", "第二关", "组合概率", "串关赔率", "期望盈亏"))
    print("-" * 100)
    hi_p = sorted(combos, key=lambda x: -x["pc"])[0]
    for i, c in enumerate(sorted(combos, key=lambda x: -x["pc"])[:8], 1):
        print("%-4d %-34s %-34s %-9s %-8.2f %+7.1f%%" %
              (i,
               "%s %s %.2f" % (c["a"]["no"], c["a"]["pick"], c["a"]["odds"][NAMES.index(c["a"]["pick"])]),
               "%s %s %.2f" % (c["b"]["no"], c["b"]["pick"], c["b"]["odds"][NAMES.index(c["b"]["pick"])]),
               "%.1f%%" % (c["pc"] * 100), c["oc"], c["ev"] * 100))
    print()

    print("=" * 100)
    print("二串一候选 · 按期望盈亏排序（仅供参考，样本量不足以支撑 EV 筛选）")
    print("=" * 100)
    for i, c in enumerate(sorted(combos, key=lambda x: -x["ev"])[:5], 1):
        print("%-4d %-34s %-34s %-9s %-8.2f %+7.1f%%" %
              (i,
               "%s %s %.2f" % (c["a"]["no"], c["a"]["pick"], c["a"]["odds"][NAMES.index(c["a"]["pick"])]),
               "%s %s %.2f" % (c["b"]["no"], c["b"]["pick"], c["b"]["odds"][NAMES.index(c["b"]["pick"])]),
               "%.1f%%" % (c["pc"] * 100), c["oc"], c["ev"] * 100))
    print()

    # 推荐口径：组合概率不低于 25% 的组合里，取期望亏损最小的。
    # 依据：521 场回测验证赔率高低不改变期望盈亏（各档两两差异全部不显著），
    #       所以在可接受的中奖率下优先挑期望亏损小、赔率高的组合。
    POOL_MIN_P = 0.25
    cand = [c for c in combos if c["pc"] >= POOL_MIN_P] or combos
    best = max(cand, key=lambda x: x["ev"])
    a, b = best["a"], best["b"]
    ia, ib = NAMES.index(a["pick"]), NAMES.index(b["pick"])
    print("=" * 100)
    print("★ 本轮推荐二串一（组合概率 ≥%.0f%% 中期望亏损最小）" % (POOL_MIN_P * 100))
    print("=" * 100)
    print("  第一关  %s  %s vs %s  ——  %s @ %.2f  （模型 %.1f%%）"
          % (a["no"], a["home"], a["away"], a["pick"], a["odds"][ia], a["p"][ia] * 100))
    print("  第二关  %s  %s vs %s  ——  %s @ %.2f  （模型 %.1f%%）"
          % (b["no"], b["home"], b["away"], b["pick"], b["odds"][ib], b["p"][ib] * 100))
    print()
    print("  组合命中率  %.1f%%" % (best["pc"] * 100))
    print("  串关赔率    %.2f  （100 元命中返 %.0f 元）" % (best["oc"], best["oc"] * 100))
    print("  期望盈亏    %+.1f%%" % (best["ev"] * 100))
    print()
    print("  对照：组合概率最高的那注是 %.1f%% @ %.2f，期望盈亏 %+.1f%%"
          % (hi_p["pc"] * 100, hi_p["oc"], hi_p["ev"] * 100))
    print("  依据：521 场回测验证赔率高低不改变期望盈亏（各档两两差异全部不显著），")
    print("        所以在中奖率可接受的前提下，选期望亏损小、赔率高的组合是白拿的上行空间。")
    print()
    print("  风险提示：这是负期望玩法。回测 547 场全打最大概率方向 ROI 约 -14%，")
    print("            两关串关的抽水按关数放大，期望回报约 77%（每注先天亏约 23%）。")
    print("            建议小额、只当娱乐，不要把它当投资。")


if __name__ == "__main__":
    main()
