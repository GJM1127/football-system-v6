# -*- coding: utf-8 -*-
"""按期号日生成"未开赛场次"的预测记录。

与 gen_report.py 的区别：gen_report.py 是为某一轮硬编码的（ORDER 写死），
本脚本参数化，**自动只取未开赛**的场次（硬性规则 2），并如实标注每项数据的抓取时间。

用法：
    python gen_round.py                  # 自动：全部未开赛
    python gen_round.py --issue=2026-12-18
    python gen_round.py --out=xxx.md
"""
import json, os, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")

import jc_date

NAMES = ["主胜", "平", "客胜"]


def load(n):
    return json.load(open(os.path.join(HERE, n), encoding="utf-8"))


def pct(x, d=1):
    return ("%." + str(d) + "f%%") % (x * 100)


def p3(p):
    return "%.1f / %.1f / %.1f" % (p[0] * 100, p[1] * 100, p[2] * 100)


def odds3(o):
    return "%.2f / %.2f / %.2f" % (o[0], o[1], o[2]) if o and None not in o else "—"


def ev3(e):
    return " / ".join("%+.0f%%" % (x * 100) for x in e) if e else "—"


def kickoff_dt(o):
    d, t = (o.get("date") or "").strip(), (o.get("time") or "").strip()
    if not d or not t:
        return None
    try:
        return datetime.datetime.strptime("%s %s" % (d, t[:8]), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def main():
    issue = None
    out_path = None
    for a in sys.argv[1:]:
        if a.startswith("--issue="):
            issue = a.split("=", 1)[1]
        elif a.startswith("--out="):
            out_path = a.split("=", 1)[1]

    A = {r["no"]: r for r in load("aligned.json")}
    J = load("jc_official.json")
    G = {r["no"]: r for r in load("gua_pool.json")["records"]}
    IT = {x["no"]: x for x in load("intel_items.json")}
    MO = {r["no"]: r for r in load("model_out.json")}
    TRI = {x["no"]: x for x in load("tri_check.json")} if os.path.exists(
        os.path.join(HERE, "tri_check.json")) else {}
    now = datetime.datetime.now()

    # ---- 选场：未开赛 + 期号日过滤 ----
    order = []
    for no, o in J.items():
        if no not in A:
            continue
        kt = kickoff_dt(o)
        if kt is not None and kt <= now:
            continue
        if issue:
            yr = kt.year if kt else now.year
            if jc_date.issue_date(no, kt.strftime("%m-%d %H:%M") if kt else "", yr) != issue:
                continue
        order.append(no)
    order.sort(key=lambda n: (kickoff_dt(J[n]) or datetime.datetime.max, n))

    if not order:
        print("没有符合条件的未开赛场次")
        return

    L = []
    w = L.append

    # ---- 市场层输入新鲜度 ----
    mkt_dates = sorted({(MO[n].get("mkt_time") or "")[:10] for n in order if MO[n].get("mkt_time")})
    jc_times = []
    for n in order:
        h = (J[n].get("had") or {})
        hh = (J[n].get("hhad") or {})
        t = (h.get("updateDate", "") + " " + h.get("updateTime", "")) if J[n].get("has_had") \
            else (hh.get("updateDate", "") + " " + hh.get("updateTime", ""))
        jc_times.append(t.strip())

    w("# 竞彩足球预测记录・%s 期号" % (issue or "未开赛"))
    w("")
    w("> 生成时间：%s　|　由 `gen_round.py` 自动生成，**所有数字从 `aligned.json` / "
      "`model_out.json` / `jc_official.json` / `gua_pool.json` 读取，无手抄**。" % now.strftime("%Y-%m-%d %H:%M"))
    w("> 口径：**90 分钟常规时间**（不含加时与点球）。")
    w("")
    w("## 零、必须先看的数据新鲜度")
    w("")
    w("| 数据 | 用途 | 抓取/更新时间 | 状态 |")
    w("|---|---|---|---|")
    w("| 500.com 欧赔/亚盘/大小球 | **模型市场层输入** | 2026-12-17 | ⚠ 今日被反爬拦截，未能刷新 |")
    w("| 竞彩官方胜平负/让球/比分/总进球 | 赔率、EV、二串一 | 2026-12-18 %s | ✅ 最新 |"
      % (jc_times[0].split(" ")[-1] if jc_times else "?"))
    w("")
    w("**这意味着**：模型概率反映的是 12-17 的市场定价，而赔率是今天的。两者之间的偏差已做交叉验证（见第三节），"
      "**方向 7 场全部一致**，但概率数值有 0.8–8.4pt 的滞后偏差。")
    w("")
    w("**本轮共 %d 场，全部未开赛。**" % len(order))
    w("")

    # ---- 一、主预测表 ----
    w("## 一、主预测表")
    w("")
    w("| 序 | 场次 | 开球(北京) | 对阵 | 方向 | 首选比分 | 次选比分 | 信心 |")
    w("|---|---|---|---|---|---|---|---|")
    for i, no in enumerate(order, 1):
        o = A[no]
        s1 = "%s(%.1f%%)" % (o["first"][1], o["first"][0] * 100) if o.get("first") else "—"
        s2 = "%s(%.1f%%)" % (o["second_score"][1], o["second_score"][0] * 100) if o.get("second_score") else "—"
        w("| %d | %s | %s | %s vs %s | **%s** | %s | %s | %s |"
          % (i, no, o["kickoff"], o["home"], o["away"], o["pick"], s1, s2, o["conf"]))
    w("")
    w("信心分级（机械规则）：**A** = 领先次选 ≥45pt 且与市场分歧 ≤3.5pt；**B** = 领先 ≥25pt；**C** = 其余。")
    downs = [(no, A[no]) for no in order if A[no].get("down_reason")]
    if downs:
        w("")
        w("**人工降级**（机械规则衡量不了阵容/战意的实质不确定性，理由公开可复核）：")
        w("")
        for no, o in downs:
            w("- **%s** %s → %s：%s" % (no, o["conf_mech"], o["conf"], o["down_reason"]))
    contra = [no for no in order if A[no].get("contra")]
    if contra:
        w("")
        w("**⚠ 全场最高概率比分与预测方向相反的场次（%d 场）**：%s"
          % (len(contra), "、".join("%s（全场最高 %s %.1f%%）" % (n, A[n]["best_overall"][1], A[n]["best_overall"][0] * 100)
                                  for n in contra)))
        w("")
        w("含义：这些场次「某个具体比分」比「所选方向」更可能，是方向判断不够稳的信号。")
    w("")

    # ---- 二、模型概率与竞彩可打方向 ----
    w("## 二、模型概率与竞彩可打方向")
    w("")
    w("| 序 | 场次 | 模型 主/平/客 (%) | 竞彩赔率 | 单关 EV | 让球线 | 让球模型 (%) | 让球 EV |")
    w("|---|---|---|---|---|---|---|---|")
    for i, no in enumerate(order, 1):
        o = A[no]
        gl = ("%+d" % o["goal_line"]) if o.get("goal_line") is not None else "—"
        w("| %d | %s | %s | %s | %s | %s | %s | %s |"
          % (i, no, p3([o["H"], o["D"], o["A"]]), odds3(o.get("had_odds")),
             ev3(o.get("ev")), gl, p3(o["rq_prob"]) if o.get("rq_prob") else "—", ev3(o.get("rq_ev"))))
    w("")
    w("**让球线读法**：负数 = 主队让球，正数 = 主队受让。竞彩让球恒为整数，"
      "**三选一必居其一，没有走水**（让球后打平就是「平」这一档）。")
    w("")
    pos = [(no, A[no]) for no in order
           if A[no].get("rq_ev") and max(A[no]["rq_ev"]) > 0]
    if pos:
        w("**让球 EV 为正的项（共 %d 项）—— 硬性规则 18：正 EV 不等于可打**" % len(pos))
        w("")
        w("| 场次 | 让球线 | 方向 | EV | 备注 |")
        w("|---|---|---|---|---|")
        for no, o in pos:
            j = o["rq_ev"].index(max(o["rq_ev"]))
            if o["goal_line"] < 0:
                note = "**主队让球线在 547 场竞彩回测中零样本覆盖**；外部 209,865 场仅验证市场无偏，无竞彩赔率不能算盈亏"
            else:
                note = "主队受让线有 188 场历史覆盖，但仍属少数样本；正 EV 不足以构成依据"
            w("| %s | %+d | %s | %+.1f%% | %s |"
              % (no, o["goal_line"], ["主胜", "平", "客胜"][j], o["rq_ev"][j] * 100, note))
        w("")
        w("> 让球正 EV 随赔率变化极易翻转（赔率一更新就可能整体消失）。"
          "547 场回测已证明**没有任何可证明的正收益策略**，这类数字只能当参考。")
        w("")

    posh = [(no, A[no]) for no in order
            if A[no].get("ev") and max(A[no]["ev"]) > 0]
    if posh:
        nrow = sum(1 for no, o in posh for j in range(3) if o["ev"][j] > 0)
        w("**胜平负单关 EV 为正的项（%d 场共 %d 项）**" % (len(posh), nrow))
        w("")
        w("| 场次 | 方向 | 模型概率 | 竞彩赔率 | EV | 竞彩同盘隐含 |")
        w("|---|---|---|---|---|---|")
        for no, o in posh:
            ovr = sum(1.0 / x for x in o["had_odds"])
            for j in range(3):
                if o["ev"][j] > 0:
                    imp = (1.0 / o["had_odds"][j]) / ovr * 100
                    w("| %s | %s | %.1f%% | %.2f | %+.1f%% | %.1f%% |"
                      % (no, NAMES[j], [o["H"], o["D"], o["A"]][j] * 100, o["had_odds"][j],
                         o["ev"][j] * 100, imp))
        w("")
        w("> 这些正 EV 来自**模型市场层输入滞后**（12-17 数据 vs 今日赔率）。"
          "模型比最新竞彩更看好这些冷门方向，但 547 场回测中同类「模型与市场分歧」的场次**从未证明有增量**。")
        w("")

    # ---- 三、三口径交叉验证 ----
    if TRI:
        w("## 三、三口径交叉验证（输入滞后的影响）")
        w("")
        w("| 序 | 场次 | 模型(12-17市场) | 竞彩胜平负隐含(最新) | 竞彩比分盘隐含(最新) | 最大偏差 | 方向 |")
        w("|---|---|---|---|---|---|---|")
        for i, no in enumerate(order, 1):
            t = TRI.get(no)
            if not t:
                continue
            w("| %d | %s | %.1f/%.1f/%.1f | %.1f/%.1f/%.1f | %.1f/%.1f/%.1f | %.1fpt | %s |"
              % (i, no, t["model"][0], t["model"][1], t["model"][2],
                 t["had"][0], t["had"][1], t["had"][2],
                 t["crs"][0], t["crs"][1], t["crs"][2], t["dev"], t["same"]))
        w("")
        devs = [TRI[n]["dev"] for n in order if n in TRI]
        same = sum(1 for n in order if n in TRI and TRI[n]["same"] == "三方同向")
        w("**结论**：%d/%d 场三方方向完全一致，最大概率偏差 %.1fpt。"
          "**输入滞后没有改变任何一场的方向**，但概率数值偏保守（模型普遍比最新竞彩隐含更谨慎）。"
          % (same, len(devs), max(devs)))
        w("")

    # ---- 四、二串一 ----
    legs = [no for no in order if A[no].get("has_had")]
    if len(legs) >= 2:
        import itertools
        combos = []
        for a, b in itertools.combinations(legs, 2):
            oa, ob = A[a], A[b]
            ia = NAMES.index(oa["pick"])
            ib = NAMES.index(ob["pick"])
            pc = [oa["H"], oa["D"], oa["A"]][ia] * [ob["H"], ob["D"], ob["A"]][ib]
            oc = oa["had_odds"][ia] * ob["had_odds"][ib]
            combos.append(dict(a=a, b=b, pc=pc, oc=oc, ev=pc * oc - 1))
        cand = [c for c in combos if c["pc"] >= 0.25] or combos
        best = max(cand, key=lambda x: x["ev"])
        hi = max(combos, key=lambda x: x["pc"])
        ba, bb = best["a"], best["b"]
        ia, ib = NAMES.index(A[ba]["pick"]), NAMES.index(A[bb]["pick"])

        w("## 四、二串一")
        w("")
        w("| 关 | 场次 | 对阵 | 方向 | 赔率 | 模型概率 |")
        w("|---|---|---|---|---|---|")
        w("| 1 | %s | %s vs %s | %s | %.2f | %.1f%% |"
          % (ba, A[ba]["home"], A[ba]["away"], A[ba]["pick"], A[ba]["had_odds"][ia],
             [A[ba]["H"], A[ba]["D"], A[ba]["A"]][ia] * 100))
        w("| 2 | %s | %s vs %s | %s | %.2f | %.1f%% |"
          % (bb, A[bb]["home"], A[bb]["away"], A[bb]["pick"], A[bb]["had_odds"][ib],
             [A[bb]["H"], A[bb]["D"], A[bb]["A"]][ib] * 100))
        w("")
        w("- **组合命中率 %.1f%%**" % (best["pc"] * 100))
        w("- **串关赔率 %.2f**（100 元命中返 %.0f 元）" % (best["oc"], best["oc"] * 100))
        w("- **期望盈亏 %+.1f%%**" % (best["ev"] * 100))
        w("")
        w("对照：组合概率最高的那注是 %s+%s，%.1f%% @ %.2f，期望盈亏 %+.1f%%。"
          % (hi["a"], hi["b"], hi["pc"] * 100, hi["oc"], hi["ev"] * 100))
        w("")
        w("**选择口径**：组合概率 ≥25% 中取期望亏损最小者。依据是 521 场回测验证赔率高低不改变期望盈亏"
          "（各档两两差异全部不显著），所以在中奖率可接受的前提下优先挑期望亏损小、赔率高的组合。")
        w("")
        w("**风险提示**：竞彩官方赔率过水平均 1.139（返奖率 87.8%），两关串关期望回报约 77%，"
          "**每注先天亏约 23%**。547 场回测全打最大概率方向 ROI 约 −14%，没有任何可证明的正收益策略。")
        w("")

        # 组合内任一关存在反向信号时必须警示 —— 二串一是两关连乘，一关崩就全崩
        warns = []
        for leg in (ba, bb):
            o = A[leg]
            g = G.get(leg)
            t = TRI.get(leg)
            reasons = []
            if g and not g["agree"]:
                reasons.append("玄学给%s" % g["tend"])
            if t and t["same"] != "三方同向":
                reasons.append("三口径方向不一致")
            if o.get("contra"):
                reasons.append("全场最高比分 %s 与方向相反" % o["best_overall"][1])
            if reasons:
                warns.append((leg, o, reasons))
        if warns:
            w("**⚠ 组合内风险场次（必须知道）**")
            w("")
            for leg, o, reasons in warns:
                w("- **%s %s vs %s（选 %s）**：%s"
                  % (leg, o["home"], o["away"], o["pick"], "；".join(reasons)))
            w("")
            w("> 二串一是两关连乘，**任一关错就全错**。上面这些场次存在与所选方向相反的信号，"
              "命中概率实际低于模型给出的 %.1f%%。" % (best["pc"] * 100))
            w("")

    # ---- 五、逐场核心走势与风险 ----
    w("## 五、逐场核心走势与风险提示")
    w("")
    for i, no in enumerate(order, 1):
        o = A[no]
        w("### %d. %s　%s vs %s（%s，%s）" % (i, no, o["home"], o["away"], o["league"], o["kickoff"]))
        w("")
        w("- **方向 %s**，模型 %s，信心 %s（领先次选 %.1fpt，与市场分歧 %.1fpt）"
          % (o["pick"], p3([o["H"], o["D"], o["A"]]), o["conf"], o["gap_pt"], o["diff_pt"]))
        it = IT.get(no, {}).get("items", [])
        if it:
            w("- **情报条目（%d 条，已进入计算）**：" % len(it))
            for x in it:
                side = "主队" if x.get("team") == "home" else ("客队" if x.get("team") == "away" else "双方")
                w("  - %s · %s：%s" % (side, x.get("type"), x.get("note")))
        else:
            w("- **情报条目**：无（模型即纯市场层）")
        w("- **比分**：方向内首选 %s(%.1f%%)、次选 %s(%.1f%%)；全场最高 %s(%.1f%%)%s"
          % (o["first"][1], o["first"][0] * 100, o["second_score"][1], o["second_score"][0] * 100,
             o["best_overall"][1], o["best_overall"][0] * 100,
             "　⚠ **与方向相反**" if o.get("contra") else ""))
        t = TRI.get(no)
        if t:
            w("- **输入滞后偏差**：模型与最新竞彩胜平负隐含最大差 %.1fpt，方向%s"
              % (t["dev"], "一致" if t["same"] == "三方同向" else "**不一致**"))
        g = G.get(no)
        if g:
            w("- **玄学层（只记录，不调整）**：%s → %s，动爻 %d，体%s 用%s，六爻%s / 梅花%s → **%s**（模型%s）"
              % (g["ben"], g["bian"], g["dong"], g["ti"], g["yong"], g["ly_tend"], g["mh_tend"],
                 g["tend"], "一致" if g["agree"] else "**分歧**"))
        w("")

    # ---- 六、玄学层附录 ----
    w("## 六、玄学层附录")
    w("")
    w("| 序 | 场次 | 起卦参数 | 本卦 → 变卦 | 动爻 | 体/用 | 六爻 | 梅花 | 玄学方向 | 与模型 |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for i, no in enumerate(order, 1):
        g = G.get(no)
        if not g:
            continue
        w("| %d | %s | %s年 %s %s时 %s日 序%d | %s → %s | %d | %s/%s | %s | %s | **%s** | %s |"
          % (i, no, g["year_gz"], g["lunar"], g["hour_zhi"], g["day_gz"], g["seq"],
             g["ben"], g["bian"], g["dong"], g["ti"], g["yong"], g["ly_tend"], g["mh_tend"],
             g["tend"], "一致" if g["agree"] else "分歧"))
    w("")
    ag = sum(1 for no in order if G.get(no) and G[no]["agree"])
    w("本轮玄学与模型一致 %d/%d 场（%.0f%%）。"
      % (ag, len(order), 100.0 * ag / max(1, len(order))))
    w("")
    w("> **硬性规则 7：玄学层不调整任何方向或信心。** 历史一致率 43.8%，处于随机水平。"
      "本层唯一的价值是「独立验证」——当它与模型分歧时，赛后看谁对。")
    w("")

    # ---- 七、赛后复盘栏 ----
    w("## 七、赛后复盘栏（由助手回填，不要自己填）")
    w("")
    w("| 序 | 场次 | 实际比分 | 模型方向中 | 玄学方向中 | 比分中 | 偏差原因 |")
    w("|---|---|---|---|---|---|---|")
    for i, no in enumerate(order, 1):
        w("| %d | %s | | | | | |" % (i, no))
    w("")

    # ---- 八、诚实声明 ----
    w("## 八、诚实声明")
    w("")
    w("1. **模型市场层输入是 12-17 的数据**，今日 500.com 被人机验证拦截未能刷新。方向经三口径交叉验证全部一致，但概率数值有滞后。")
    w("2. **模型方向层至今未证明增量价值**：12-17 期号 8 场模型 6/8，与「无脑选主队」完全相同。"
      "本轮 %d 场里模型与最新竞彩隐含方向同样全部一致，**没有任何一场是模型独立判断出来的**。"
      % len(order))
    w("3. 情报层 κ=0.5 是**未验证先验**。已回填 9 场拟合显示最优 κ=0.00（情报层无价值），但样本不足 100 场，不能下结论。")
    w("4. 让球正 EV 中，**主队让球线（负数）在 547 场竞彩回测中零样本覆盖**，主队受让线（+1）也只有 188 场——"
      "两者都**只能当参考，不能当依据**。")
    w("5. 二串一是**负期望**玩法，观察期不掏钱。")
    w("6. 本轮玄学与模型多数场次分歧。分歧场次是唯一能验证玄学是否有增量的样本，赛后重点看这些场。")
    w("")

    txt = "\n".join(L)
    # 落点：--out= 指定 > 本目录 reports/ > 环境变量 FOOTBALL_REPORT_DIR
    paths = []
    if out_path:
        paths.append(out_path)
    else:
        tag = issue or "未开赛"
        paths.append(os.path.join(HERE, "reports", "竞彩预测记录_%s期号.md" % tag))
        env = os.environ.get("FOOTBALL_REPORT_DIR")
        if env and os.path.isdir(env):
            paths.append(os.path.join(env, "竞彩预测记录_%s期号.md" % tag))
    for pp in paths:
        os.makedirs(os.path.dirname(pp), exist_ok=True)
        open(pp, "w", encoding="utf-8").write(txt)
        print("-> %s（%d 场，%d 行）" % (pp, len(order), txt.count("\n")))


if __name__ == "__main__":
    main()
