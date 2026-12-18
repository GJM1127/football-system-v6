# -*- coding: utf-8 -*-
"""每日对比：正常预测（模型）vs 玄学预测（时间起卦+场次序号报数）

核心问题不是"各自命中率多少"，而是——
【分歧场次里谁对】。
如果分歧时玄学命中明显高于模型，玄学才有增量价值；
如果两者在分歧场次里命中差不多，玄学就是噪声，应当继续不采信。

数据来源
--------
gua_pool.json  : 玄学经验池，含 tend(玄学方向) / model_dir(模型方向) / agree / 待回填字段
intel_log.json : 模型 A/B 日志，含 κ=0 与 κ=0.5 概率 / 待回填赛果
"""
import json, os, sys, math
HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")

GUA = os.path.join(HERE, "gua_pool.json")
LOG = os.path.join(HERE, "intel_log.json")
NAMES = ["主胜", "平", "客胜"]


def y_of(gh, ga):
    return NAMES.index("主胜") if gh > ga else (NAMES.index("平") if gh == ga else NAMES.index("客胜"))


def load():
    if not os.path.exists(GUA):
        return []
    g = json.load(open(GUA, encoding="utf-8"))
    recs = g["records"] if isinstance(g, dict) else g
    out = []
    for r in recs:
        if r.get("gh") is None or r.get("ga") is None:
            continue
        out.append(r)
    return out


def main():
    allrecs = (json.load(open(GUA, encoding="utf-8"))["records"]
               if os.path.exists(GUA) else [])
    recs = load()
    pending = len(allrecs) - len(recs)
    print("=" * 76)
    print("每日对比：模型 vs 玄学")
    print("=" * 76)
    print("经验池累计 %d 场，已回填 %d 场，待回填 %d 场" % (len(allrecs), len(recs), pending))

    # 按【期号日】分轮统计 —— 2026-12-18 审计教训：
    # 之前把不同期号的场次混在一份复盘里（把 12-18 期号的周五001 算进 12-17 轮次），
    # 导致"昨天有几场"这种基本事实都算错。期号日与开球日不同，必须显式分开。
    import collections
    by_issue = collections.defaultdict(list)
    for r in recs:
        by_issue[r.get("date") or "?"].append(r)
    print()
    print("按【期号日/销售日】分轮（开球日可能落在次日，勿混）：")
    print("  %-13s %-6s %-10s %-12s %-12s" % ("期号日", "场次", "已完场", "模型命中", "无脑主队"))
    for k in sorted(by_issue):
        v = by_issue[k]
        mh = sum(1 for r in v if r["model_dir"] == NAMES[y_of(r["gh"], r["ga"])])
        nv = sum(1 for r in v if r["gh"] > r["ga"])
        print("  %-13s %-6d %-10d %-12s %-12s"
              % (k, len(v), len(v), "%d/%d" % (mh, len(v)), "%d/%d" % (nv, len(v))))
    print()

    if not recs:
        print()
        print("尚无已回填赛果。赛后请运行：")
        print("  python fill_results.py <销售日> [更多日期...]   # 一次回填两个日志")
        print("  python daily_compare.py                          # 再跑本对比")
        return

    n = len(recs)
    m_hit = sum(1 for r in recs if r["model_dir"] == NAMES[y_of(r["gh"], r["ga"])])
    g_hit = sum(1 for r in recs if r["tend"] == NAMES[y_of(r["gh"], r["ga"])])
    agree = [r for r in recs if r.get("agree")]
    diff = [r for r in recs if not r.get("agree")]

    print()
    print("-" * 76)
    print("一、总体命中")
    print("-" * 76)
    print("  模型方向   %3d / %d = %5.1f%%" % (m_hit, n, m_hit / n * 100))
    print("  玄学方向   %3d / %d = %5.1f%%" % (g_hit, n, g_hit / n * 100))
    print("  （模型与玄学一致场次 %d 场，分歧 %d 场）" % (len(agree), len(diff)))
    print()

    print("-" * 76)
    print("二、关键检验①：模型 vs 「无脑选主队」基线")
    print("-" * 76)
    # 最容易高估模型的地方：若模型恰好总选主队，而样本里主队又普遍赢，
    # 命中率看起来高，实际零增量价值。必须与朴素基线并列报。
    naive = sum(1 for r in recs if r["gh"] > r["ga"])
    all_home = sum(1 for r in recs if r["model_dir"] == "主胜")
    print("  模型方向命中       %3d / %d = %5.1f%%" % (m_hit, n, m_hit / n * 100))
    print("  无脑选主队命中     %3d / %d = %5.1f%%" % (naive, n, naive / n * 100))
    print("  差值               %+.1fpt" % ((m_hit - naive) / n * 100))
    print("  模型选主胜的场次   %d / %d" % (all_home, n))
    print()
    if m_hit == naive and all_home == n:
        print("  ⚠ 本轮模型全部选主胜，且命中率与无脑选主队完全相同 —— 零增量价值。")
        print("    命中率只反映「这批比赛主队赢得多」，不能说明模型准。")
    elif m_hit <= naive:
        print("  ⚠ 模型未跑赢无脑选主队，方向层在本轮没有证明价值。")
    else:
        print("  模型跑赢无脑选主队 %+.1fpt（样本 %d 场，仍需更大样本确认）。"
              % ((m_hit - naive) / n * 100, n))
    if all_home == n:
        print("  「主队非热门」场次本轮零样本 —— 模型真正的区分能力无法评估。")
    print()

    print("-" * 76)
    print("三、关键检验②：分歧场次里谁对")
    print("-" * 76)
    if not diff:
        print("  暂无分歧场次")
    else:
        dm = sum(1 for r in diff if r["model_dir"] == NAMES[y_of(r["gh"], r["ga"])])
        dg = sum(1 for r in diff if r["tend"] == NAMES[y_of(r["gh"], r["ga"])])
        print("  分歧 %d 场中：" % len(diff))
        print("    模型对  %3d 场 = %5.1f%%" % (dm, dm / len(diff) * 100))
        print("    玄学对  %3d 场 = %5.1f%%" % (dg, dg / len(diff) * 100))
        print()
        se = math.sqrt(0.25 / len(diff))
        gap = (dg - dm) / len(diff)
        print("    差距 %+.1fpt，标准误约 %.1fpt" % (gap * 100, se * 100))
        if len(diff) < 30:
            print("    ⚠ 分歧样本仅 %d 场，远不足以判定。至少要 50 场以上。" % len(diff))
        elif abs(gap) < 1.96 * se:
            print("    判定：差距在随机范围内，玄学未提供增量信息，继续不采信。")
        elif gap > 0:
            print("    判定：玄学在分歧场次明显更准，值得进一步验证并考虑纳入。")
        else:
            print("    判定：玄学在分歧场次明显更差，应当废弃。")
    print()

    print("-" * 76)
    print("四、一致场次")
    print("-" * 76)
    if agree:
        am = sum(1 for r in agree if r["model_dir"] == NAMES[y_of(r["gh"], r["ga"])])
        print("  一致 %d 场，命中 %d 场 = %.1f%%" % (len(agree), am, am / len(agree) * 100))
        print("  （一致场次双方方向相同，命中即同时命中）")
    else:
        print("  暂无一致场次")
    print()

    print("-" * 76)
    print("五、比分")
    print("-" * 76)
    # 两套口径必须分开报，不可混用：
    #   全部比分 top1/top3 —— 与 backtest.py 的 10.60% / 28.88% 基准同口径
    #   方向内首选/次选    —— dir_scores 口径，基准未单独统计，仅作参考
    s1 = sum(1 for r in recs if r.get("model_score1") == "%d-%d" % (r["gh"], r["ga"]))
    s2 = sum(1 for r in recs if r.get("model_score2") == "%d-%d" % (r["gh"], r["ga"]))
    print("  【全部比分口径】可与回测基准直接对比")
    have_top = [r for r in recs if r.get("top1_all")]
    if have_top:
        t1 = sum(1 for r in have_top if r["top1_all"] == "%d-%d" % (r["gh"], r["ga"]))
        t3 = sum(1 for r in have_top if "%d-%d" % (r["gh"], r["ga"]) in (r.get("top3_all") or []))
        print("    首选比分   %3d / %d = %5.1f%%   （回测基准 10.60%%）"
              % (t1, len(have_top), 100.0 * t1 / len(have_top)))
        print("    前三比分   %3d / %d = %5.1f%%   （回测基准 28.88%%）"
              % (t3, len(have_top), 100.0 * t3 / len(have_top)))
    else:
        print("    （记录缺少 top1_all/top3_all，请先运行 python pool.py rebuild）")
    print()
    print("  【方向内口径】dir_scores，基准未单独统计，仅作参考")
    print("    方向内首选 %3d / %d = %5.1f%%" % (s1, n, 100.0 * s1 / n))
    print("    方向内次选 %3d / %d = %5.1f%%" % (s2, n, 100.0 * s2 / n))
    print()

    print("-" * 76)
    print("六、逐场明细")
    print("-" * 76)
    print("%-9s %-22s %-7s %-8s %-7s %-8s %-7s %-7s" %
          ("场次", "对阵", "比分", "模型", "中", "玄学", "中", "一致"))
    for r in sorted(recs, key=lambda x: (x["date"], x["no"])):
        act = NAMES[y_of(r["gh"], r["ga"])]
        mok = "✓" if r["model_dir"] == act else "✗"
        gok = "✓" if r["tend"] == act else "✗"
        print("%-9s %-22s %-7s %-8s %-7s %-8s %-7s %-7s" %
              (r["no"], "%s vs %s" % (r["home"], r["away"]),
               "%d-%d" % (r["gh"], r["ga"]), r["model_dir"], mok,
               r["tend"], gok, "是" if r.get("agree") else "否"))


if __name__ == "__main__":
    main()
