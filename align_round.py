# -*- coding: utf-8 -*-
"""
align_round.py — 按当前架构（基本面权重 0 + 情报层挂市场 λ）重算一轮全部派生量。

用途：当架构修订后，用它生成与 model3.py 口径完全一致的新架构数据，
     供预测记录文档对齐，避免手抄旧架构数字。

用法：
    python align_round.py              # 打印对比表
    python align_round.py --json       # 输出 aligned.json

口径说明：
  λ_最终 = λ_市场 × (情报乘数)^κ，κ 默认 0.5（先验，未验证）
  κ=0 即纯市场层，与 model3.py 在 W_FUND_BASE=0 下的输出完全一致（已验证 16/16）
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")

from model3_head import dc_matrix, probs, MAXG, f  # noqa: E402

KAPPA = 0.5


def load(name):
    return json.load(open(os.path.join(HERE, name), encoding="utf-8"))


def rq_probs(M, gl):
    """竞彩让球胜平负：主队进球 + 让球线 - 客队进球"""
    rH = rD = rA = 0.0
    for i in range(MAXG + 1):
        for j in range(MAXG + 1):
            d = i + gl - j
            if d > 0:
                rH += M[i][j]
            elif d == 0:
                rD += M[i][j]
            else:
                rA += M[i][j]
    return rH, rD, rA


def confidence(gap_pt, diff_pt):
    """机械规则（客观值）：
        A = 领先次选 ≥45pt 且 与市场分歧 ≤3.5pt
        B = 领先次选 ≥25pt
        C = 其余
    人工降级不在这里做 —— 见 MANUAL_DOWNGRADE，保持判断可见、可复核。"""
    if gap_pt >= 45 and diff_pt <= 3.5:
        return "A"
    if gap_pt >= 25:
        return "B"
    return "C"


# 人工降级：必须写明理由，供复核。删掉任何一条都要说明。
# 机械规则只衡量"模型领先幅度 + 与市场分歧"，不衡量阵容/战意的实质不确定性。
# 下列三场是本轮仅有的、情报层面存在实质不确定性的场次。
MANUAL_DOWNGRADE = {
    "周四002": ("A", "B", "特温特 8 人伤缺（含头号射手韦格霍斯特 25 场 12 球 6 助）"
                      "且 2 天后客战费耶诺德；阿拉木图必须取胜且无国内联赛牵制。"
                      "机械 A 仅反映市场分歧小，未反映阵容与赛程的实质不确定性"),
    "周四006": ("A", "B", "摩纳哥已锁定前八、战意只剩净胜球、明确存在轮换风险，"
                      "且缺头号射手布伦纳与万德松、戈洛文两名核心。"
                      "本场让球客 EV 高达 +48%，与该不确定性直接相关，须并列看待"),
    "周四007": ("B", "C", "根特 2 名主力中卫缺阵 + 亚盘降盘 + 主帅称可能用青年队收尾，"
                      "阵容不确定性实质存在"),
}


def main():
    as_json = "--json" in sys.argv
    mo = {r["no"]: r for r in load("model_out.json")}
    lg = {r["no"]: r for r in load("intel_log.json")}
    order = sorted(mo.keys(), key=lambda x: (0 if x.startswith("周四") else 1, x))

    out = []
    for no in order:
        r, L = mo[no], lg[no]
        agg = L["agg"]
        # κ=0.5 下的 λ —— 公式必须与 intel.apply_intel 完全一致：
        #   mh = att_h * def_a   （主队进攻 × 客队防守漏洞）
        #   ma = att_a * def_h
        mh = agg["att_h"] * agg["def_a"]
        ma = agg["att_a"] * agg["def_h"]
        lh = L["lh_m"] * (mh ** KAPPA)
        la = L["la_m"] * (ma ** KAPPA)
        M = dc_matrix(lh, la)
        H, D, A = probs(M)

        flat = sorted([(M[i][j], f"{i}-{j}") for i in range(9) for j in range(9)], reverse=True)
        pick = max(range(3), key=lambda i: [H, D, A][i])
        names = ["主胜", "平", "客胜"]

        def in_dir(s, pk):
            a, b = s.split("-")
            a, b = int(a), int(b)
            return (a > b) if pk == 0 else ((a == b) if pk == 1 else (a < b))

        dir_scores = [(p, s) for p, s in flat if in_dir(s, pick)][:4]
        best_overall = flat[0]
        contra = not in_dir(best_overall[1], pick)

        second = sorted(range(3), key=lambda i: -[H, D, A][i])[1]
        gap = [H, D, A][pick] - [H, D, A][second]
        mkt = r["mkt"]
        diff = abs([H, D, A][pick] - mkt[pick])

        # 胜平负 EV
        ev = None
        if r["has_had"] and r["had_odds"]:
            o = r["had_odds"]
            ev = [H * o[0] - 1, D * o[1] - 1, A * o[2] - 1]

        # 让球
        rq = rq_ev = None
        if r["goal_line"] is not None:
            rq = rq_probs(M, int(r["goal_line"]))
            if r["hhad_odds"] and None not in r["hhad_odds"]:
                o = r["hhad_odds"]
                rq_ev = [rq[0] * o[0] - 1, rq[1] * o[1] - 1, rq[2] * o[2] - 1]

        # 机械信心 + 人工降级
        conf = confidence(gap * 100, diff * 100)
        conf_mech = conf
        down_reason = None
        if no in MANUAL_DOWNGRADE:
            frm, to, why = MANUAL_DOWNGRADE[no]
            if conf == frm:
                conf = to
                down_reason = why
            else:
                raise ValueError("%s 人工降级表写的是 %s->%s，但机械值为 %s，"
                                 "说明架构变了，请重新判断" % (no, frm, to, conf))

        # 交叉校验：与 intel_build.py 记录的 p_intel 是否一致
        pi = L.get("p_intel")
        chk = max(abs(H - pi[0]), abs(D - pi[1]), abs(A - pi[2])) if pi else None

        out.append(dict(
            no=no, home=r["home"], away=r["away"], league=r["league"],
            kickoff=r["kickoff"], pick=names[pick],
            H=round(H, 6), D=round(D, 6), A=round(A, 6),
            lh=round(lh, 4), la=round(la, 4),
            lh_m=L["lh_m"], la_m=L["la_m"], agg=agg,
            gap_pt=round(gap * 100, 2), diff_pt=round(diff * 100, 2),
            conf=conf, conf_mech=conf_mech, down_reason=down_reason,
            contra=contra, best_overall=best_overall,
            first=dir_scores[0] if dir_scores else None,
            second_score=dir_scores[1] if len(dir_scores) > 1 else None,
            had_odds=r["had_odds"], has_had=r["has_had"], ev=ev,
            goal_line=r["goal_line"], hhad_odds=r["hhad_odds"],
            rq_prob=rq, rq_ev=rq_ev,
            old_H=r["H"], old_D=r["D"], old_A=r["A"],
            old_rq=r["rq_prob"], old_rq_ev=r["rq_ev"],
            chk_vs_p_intel=chk,
        ))

    # 始终写盘。历史教训：本脚本曾只在 --json 模式下写 aligned.json，
    # 默认只打印，导致"屏幕看着是新值、文件里还是旧值"，已交付文档跟着错。
    json.dump(out, open(os.path.join(HERE, "aligned.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    if as_json:
        print("-> aligned.json")
        return
    print("-> aligned.json（已写盘）")

    print("=" * 118)
    print("新架构（基本面权重 0 + 情报层挂市场 λ，κ=%.1f）全部派生量" % KAPPA)
    print("=" * 118)
    print("%-8s %-22s %-5s %-19s %-7s %-6s %-6s %-19s %s"
          % ("场次", "对阵", "方向", "主/平/客(%)", "信心", "领先pt", "分歧pt", "让球 主/平/客(%)", "让球EV"))
    print("-" * 118)
    for o in out:
        ev = ""
        if o["rq_ev"]:
            ev = "/".join("%+.0f%%" % (x * 100) for x in o["rq_ev"])
        rq = "/".join("%.1f" % (x * 100) for x in o["rq_prob"]) if o["rq_prob"] else "—"
        print("%-8s %-22s %-5s %-19s %-6s %-7.1f %-6.1f %-19s %s"
              % (o["no"], o["home"][:9] + " vs " + o["away"][:9], o["pick"],
                 "%.1f/%.1f/%.1f" % (o["H"] * 100, o["D"] * 100, o["A"] * 100),
                 o["conf"], o["gap_pt"], o["diff_pt"], rq, ev))

    print()
    print("=" * 118)
    print("与旧架构（已交付数字）的差异")
    print("=" * 118)
    print("%-8s %-21s %-21s %-8s %-21s %-21s"
          % ("场次", "旧 主/平/客", "新 主/平/客", "方向", "旧 让球", "新 让球"))
    print("-" * 118)
    for o in out:
        old = "%.1f/%.1f/%.1f" % (o["old_H"] * 100, o["old_D"] * 100, o["old_A"] * 100)
        new = "%.1f/%.1f/%.1f" % (o["H"] * 100, o["D"] * 100, o["A"] * 100)
        orq = "/".join("%.1f" % (x * 100) for x in o["old_rq"]) if o["old_rq"] else "—"
        nrq = "/".join("%.1f" % (x * 100) for x in o["rq_prob"]) if o["rq_prob"] else "—"
        print("%-8s %-21s %-21s %-8s %-21s %-21s"
              % (o["no"], old, new, o["pick"], orq, nrq))

    print()
    print("=" * 118)
    print("比分（方向内）")
    print("=" * 118)
    for o in out:
        s1 = "%s(%.1f%%)" % (o["first"][1], o["first"][0] * 100) if o["first"] else "—"
        s2 = "%s(%.1f%%)" % (o["second_score"][1], o["second_score"][0] * 100) if o["second_score"] else "—"
        bo = "%s(%.1f%%)" % (o["best_overall"][1], o["best_overall"][0] * 100)
        flag = "  ⚠全场最高与方向相反" if o["contra"] else ""
        print("%-8s %-5s 首选 %-14s 次选 %-14s 全场最高 %-14s%s"
              % (o["no"], o["pick"], s1, s2, bo, flag))

    print()
    print("=" * 118)
    print("交叉校验：与 intel_log.json 的 p_intel 是否一致")
    print("=" * 118)
    TOL = 1e-6          # 与上面判 OK 的阈值必须一致，否则会出现"全 OK 却报不一致"
    bad = 0
    for o in out:
        c = o["chk_vs_p_intel"]
        ok = "OK" if (c is not None and c < TOL) else ("DIFF %.9f" % c if c is not None else "无记录")
        if c is None or c >= TOL:
            bad += 1
        print("%-8s %s" % (o["no"], ok))
    print()
    print("不一致：%d / %d" % (bad, len(out)))


if __name__ == "__main__":
    main()
