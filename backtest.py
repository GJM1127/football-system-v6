# -*- coding: utf-8 -*-
"""回测：检验模型是否真的比「直接看赔率」强。
复用 model3.py 的函数定义（只取主流程之前的部分），不改动 model3.py 本身。

变体：
  V0 市场去水基线      —— 欧赔加权去水概率直接当预测
  V1 模型市场层        —— 欧赔+亚盘+大小球 拟合出 λ，再双泊松+Dixon-Coles
  V2 模型+基本面(全)   —— V1 与基本面层 65:35 融合（form 已剔除本场，积分榜原样）
  V3 模型+基本面(仅近期) —— 同上，但剔除积分榜（规避积分榜可能含本场的泄漏风险）

注意：历史页的「近期战绩」包含该场本身，必须剔除，否则未来数据泄漏。
"""
import os, json, re, math, sys

HERE = os.path.dirname(os.path.abspath(__file__))

# raw_hist 路径解析：环境变量 > 本目录 > 历史归档目录
def _raw_hist(here):
    import os as _os
    for p in (_os.environ.get("FOOTBALL_RAW_HIST"),
              _os.path.join(here, "raw_hist"),
              r"C:\Users\Administrator\Doubao\chats\2026-12-17\new-chat\raw_hist"):
        if p and _os.path.isdir(p):
            return p
    return _os.path.join(here, "raw_hist")


sys.path.insert(0, HERE)
from parse_all import parse_odds_table, parse_line_table, parse_form, parse_standings

# ---- 复用 model3.py 的常量与函数 ----
_src = open(os.path.join(HERE, "model3.py"), encoding="utf-8").read()
_cut = _src.index("# ---------- 主流程 ----------")
NS = {"__file__": os.path.join(HERE, "model3.py"), "__name__": "model3_head"}
exec(compile(_src[:_cut], "model3_head", "exec"), NS)
f = NS["f"]; devig3 = NS["devig3"]; line_num = NS["line_num"]
market_signal = NS["market_signal"]; book_lines = NS["book_lines"]; rep_book = NS["rep_book"]
dc_matrix = NS["dc_matrix"]; probs = NS["probs"]; fit_market = NS["fit_market"]
fundamental = NS["fundamental"]; margin_dist = NS["margin_dist"]
CLAMP_LO = NS["CLAMP_LO"]; CLAMP_HI = NS["CLAMP_HI"]

# V2/V3 变体的存在意义就是【检验基本面层】，必须固定用历史权重 0.35，
# 不能跟随生产权重 model3.W_FUND_BASE（现已归零）。
# 若跟随生产权重，V2/V3 会退化成 V1 的副本，sweep_fund.py 也会因 wf2 全为 0 而崩溃，
# "基本面层有害"这一结论将无法复现。
W_FUND_BACKTEST = 0.35
W_FUND_BASE = W_FUND_BACKTEST

RAWH = _raw_hist(HERE)
def rd(kind, fid):
    p = os.path.join(RAWH, "%s-%s.html" % (kind, fid))
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""

def jc_odds(ouzhi):
    """竞彩官方（官*）即时胜平负赔率；这才是实际可投注的赔率"""
    for r in ouzhi:
        if r.get("company", "").startswith("官"):
            lv = r.get("live") or []
            v = [f(lv[i]) if i < len(lv) else None for i in range(3)]
            if all(x and x > 1.0 for x in v):
                return v
    return [0.0, 0.0, 0.0]

matches = json.load(open(os.path.join(HERE, "hist_matches.json"), encoding="utf-8"))
print("回测样本：%d 场" % len(matches))

recs = []
skip = {"nopage": 0, "nomkt": 0, "nofit": 0}
for m in matches:
    fid = m["fid"]
    oz = rd("ouzhi", fid)
    if not oz:
        skip["nopage"] += 1; continue
    mrec = dict(m)
    mrec["ouzhi"] = parse_odds_table(oz)
    mrec["yazhi"] = parse_line_table(rd("yazhi", fid))
    mrec["daxiao"] = parse_line_table(rd("daxiao", fid))
    sj = rd("shuju", fid)
    mrec["standings_league"] = parse_standings(sj, "赛前联赛积分排名")
    mrec["standings_cup"] = parse_standings(sj, "赛前杯赛排名")
    fm = parse_form(sj)
    # 剔除本场本身，避免未来数据泄漏
    md = "26-" + m["kickoff"][:5]
    cleaned = {}
    for nm, gs in fm.items():
        cleaned[nm] = [g for g in gs if g.get("date") != md]
    mrec["form"] = cleaned
    mrec["form_raw_n"] = sum(len(v) for v in fm.values())
    mrec["form_clean_n"] = sum(len(v) for v in cleaned.values())

    ms = market_signal(mrec)
    if not ms:
        skip["nomkt"] += 1; continue
    az = book_lines(mrec, "yazhi"); tt = book_lines(mrec, "daxiao")
    azc, azv = rep_book(az); ttc, ttv = rep_book(tt)
    tot_line = ttv["live_line"] if ttv else None
    tot_up = ttv["live_up"] if ttv else None
    T0 = tot_line + max(-0.6, min(0.9, (0.85 - tot_up) * 1.6)) if (tot_line is not None and tot_up is not None) else None
    az_fit = None
    if azv and azv["live_line"] is not None and azv["live_up"]:
        w = azv["live_up"]
        if w > 0:
            az_fit = (azv["live_line"], 1.0 / (1.0 + w))
    try:
        loss, lh_m, la_m = fit_market(ms["mix"], T0, az_fit)
    except Exception:
        skip["nofit"] += 1; continue

    M = dc_matrix(lh_m, la_m)
    H, D, A = probs(M)
    flat = sorted([(M[i][j], "%d-%d" % (i, j)) for i in range(0, 9) for j in range(0, 9)], reverse=True)

    # 基本面（两种口径）
    fu_all = fundamental(mrec)
    mrec2 = dict(mrec); mrec2["standings_league"] = {}; mrec2["standings_cup"] = {}
    fu_form = fundamental(mrec2)

    def blend(fu):
        if not fu:
            return (lh_m, la_m), 0.0
        lh_f = fu["lh"]; la_f = fu["la"]
        w_f = W_FUND_BASE
        dev = abs((lh_f + la_f) - (lh_m + la_m)) / (lh_m + la_m)
        if dev > 0.25:
            w_f *= 0.5
        lh_f = min(max(lh_f, lh_m * CLAMP_LO), lh_m * CLAMP_HI)
        la_f = min(max(la_f, la_m * CLAMP_LO), la_m * CLAMP_HI)
        return (lh_m * (1 - w_f) + lh_f * w_f, la_m * (1 - w_f) + la_f * w_f), w_f

    (lh2, la2), wf2 = blend(fu_all)
    M2 = dc_matrix(lh2, la2); H2, D2, A2 = probs(M2)
    (lh3, la3), wf3 = blend(fu_form)
    M3 = dc_matrix(lh3, la3); H3, D3, A3 = probs(M3)

    gh, ga = m["gh"], m["ga"]
    y = [1, 0, 0] if gh > ga else ([0, 1, 0] if gh == ga else [0, 0, 1])
    bo = jc_odds(mrec["ouzhi"])

    # 大小球
    # 口径说明（与 model3.py 严格对齐）：
    #   over_p      = P(总进球 > 盘口)          无条件，含走水质量，用于算 EV
    #   over_p_cond = P(总进球 > 盘口 | ≠ 盘口) 条件，排除走水，用于比命中率
    # 本脚本第 227-230 行统计命中率时用的是 tot_dir（方向），实际样本已排除走水
    # （actual_over 为 None 的场次被过滤），所以命中率是条件口径，只能和 over_p_cond 比。
    over_p = None; tot_dir = None; over_p_cond = None; push_p = None
    if tot_line is not None:
        dist = margin_dist(M)
        # 全场总进球大于盘口（走盘不计）
        from_ = 0.0
        # 直接从 M 求 P(总进球 > line)
        p_over = 0.0; p_under = 0.0; p_push = 0.0
        for i in range(13):
            for j in range(13):
                p = M[i][j]
                if i + j > tot_line: p_over += p
                elif i + j < tot_line: p_under += p
                else: p_push += p
        tot_dir = 1 if p_over > p_under else 0
        over_p = p_over
        push_p = p_push
        over_p_cond = p_over / (p_over + p_under) if (p_over + p_under) > 0 else None
        actual_over = 1 if (gh + ga) > tot_line else (0 if (gh + ga) < tot_line else None)

    # 竞彩让球胜平负（历史列表页带 sp_sr 标记的场次）
    rq = m.get("jc_rq") or ""
    rq_p = None; rq_y = None
    if rq and re.match(r"^[+-]?\d+$", rq):
        L = int(rq)
        p = [0.0, 0.0, 0.0]
        for i in range(13):
            for j in range(13):
                w = M[i][j]
                if i + L > j: p[0] += w
                elif i + L == j: p[1] += w
                else: p[2] += w
        rq_p = p
        rq_y = 0 if gh + L > ga else (1 if gh + L == ga else 2)

    recs.append(dict(fid=fid, no=m["no"], league=m["league"], home=m["home"], away=m["away"],
                     gh=gh, ga=ga, y=y, bo=bo,
                     p0=list(ms["mix"]), p1=[H, D, A], p2=[H2, D2, A2], p3=[H3, D3, A3],
                     top1=flat[0][1], top3=[x[1] for x in flat[:3]],
                     score="%d-%d" % (gh, ga),
                     tot_line=tot_line, tot_dir=tot_dir,
                     over_p=over_p, over_p_cond=over_p_cond, push_p=push_p,
                     actual_over=actual_over, az_line=azv["live_line"] if azv else None,
                     rq=L if rq_p else None, rq_p=rq_p, rq_y=rq_y,
                     form_raw_n=mrec["form_raw_n"], form_clean_n=mrec["form_clean_n"],
                     wf2=wf2, wf3=wf3, fu_all=bool(fu_all), fu_form=bool(fu_form),
                     lh_m=lh_m, la_m=la_m, lh2=lh2, la2=la2, lh3=lh3, la3=la3))

print("有效样本：%d 场（跳过 无页%d / 无欧赔%d / 拟合失败%d）" % (len(recs), skip["nopage"], skip["nomkt"], skip["nofit"]))
json.dump(recs, open(os.path.join(HERE, "backtest_raw.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# ================= 指标 =================
NAMES = ["主胜", "平", "客胜"]
def argmax(p): return max(range(3), key=lambda i: p[i])

def brier(p, y): return sum((p[i] - y[i]) ** 2 for i in range(3))
def logloss(p, y):
    return -math.log(max(min(p[argmax(y)], 1 - 1e-9), 1e-9))

print("\n================ 一、胜平负方向命中率 ================")
print("%-26s %8s %8s %8s" % ("变体", "命中率", "Brier", "LogLoss"))
print("-" * 56)
res = {}
for key, label in [("p0", "V0 市场去水基线"), ("p1", "V1 模型市场层"),
                   ("p2", "V2 模型+基本面(全)"), ("p3", "V3 模型+基本面(仅近期)")]:
    hit = sum(1 for r in recs if argmax(r[key]) == argmax(r["y"]))
    br = sum(brier(r[key], r["y"]) for r in recs) / len(recs)
    ll = sum(logloss(r[key], r["y"]) for r in recs) / len(recs)
    res[key] = (hit, br, ll)
    print("%-26s %7.2f%% %8.4f %8.4f" % (label, 100.0 * hit / len(recs), br, ll))
print("（Brier / LogLoss 越低越好）")

print("\n================ 二、分层命中率（按模型最大概率） ================")
for key, label in [("p0", "V0 市场去水"), ("p1", "V1 模型市场层"), ("p2", "V2 模型+基本面")]:
    print("\n%s" % label)
    print("  %-12s %8s %8s %10s" % ("概率区间", "场次", "命中率", "理论期望"))
    for lo, hi in [(0.0, 0.35), (0.35, 0.45), (0.45, 0.55), (0.55, 0.65), (0.65, 0.75), (0.75, 1.01)]:
        sub = [r for r in recs if lo <= max(r[key]) < hi]
        if not sub: continue
        h = sum(1 for r in sub if argmax(r[key]) == argmax(r["y"]))
        exp = sum(max(r[key]) for r in sub) / len(sub)
        print("  %.2f-%.2f    %8d %7.2f%% %9.2f%%" % (lo, hi, len(sub), 100.0 * h / len(sub), 100.0 * exp))

print("\n================ 三、比分命中率 ================")
t1 = sum(1 for r in recs if r["top1"] == r["score"])
t3 = sum(1 for r in recs if r["score"] in r["top3"])
print("首选比分命中：%d/%d = %.2f%%" % (t1, len(recs), 100.0 * t1 / len(recs)))
print("前三比分命中：%d/%d = %.2f%%" % (t3, len(recs), 100.0 * t3 / len(recs)))
# 基准：若随机猜一个比分
print("（对照：泊松模型下单一比分概率通常 8-14%%，top3 通常 25-35%%）")

print("\n================ 四、大小球方向 ================")
sub = [r for r in recs if r["tot_dir"] is not None and r["actual_over"] is not None]
h = sum(1 for r in sub if r["tot_dir"] == r["actual_over"])
print("有效 %d 场，命中 %d = %.2f%%" % (len(sub), h, 100.0 * h / len(sub)))

print("\n================ 五、理论盈利率（按竞彩官方赔率，官*行） ================")
for key, label in [("p0", "V0 市场去水"), ("p1", "V1 模型市场层"), ("p2", "V2 模型+基本面")]:
    # 策略A：每场都打模型最大概率方向
    st = 0.0; n = 0; wins = 0
    for r in recs:
        i = argmax(r[key]); o = r["bo"][i]
        if o <= 1.0: continue
        n += 1
        if argmax(r["y"]) == i:
            st += (o - 1); wins += 1
        else:
            st -= 1
    print("%-18s 策略A 全打：%d 注（命中%d）盈亏 %+.2f 单位，ROI %+.2f%%" % (
        label, n, wins, st, 100.0 * st / n if n else 0))
    # 策略B：只在 模型概率×竞彩赔率 > 1.05 时打
    st = 0.0; n = 0; wins = 0
    for r in recs:
        i = argmax(r[key]); o = r["bo"][i]
        if o <= 1.0 or r[key][i] * o <= 1.05: continue
        n += 1
        if argmax(r["y"]) == i:
            st += (o - 1); wins += 1
        else:
            st -= 1
    print("%-18s 策略B EV>5%%：%d 注（命中%d）盈亏 %+.2f 单位，ROI %+.2f%%" % (
        "", n, wins, st, 100.0 * st / n if n else 0))
    # 策略C：只在 模型概率×竞彩赔率 > 1.15 时打
    st = 0.0; n = 0; wins = 0
    for r in recs:
        i = argmax(r[key]); o = r["bo"][i]
        if o <= 1.0 or r[key][i] * o <= 1.15: continue
        n += 1
        if argmax(r["y"]) == i:
            st += (o - 1); wins += 1
        else:
            st -= 1
    print("%-18s 策略C EV>15%%：%d 注（命中%d）盈亏 %+.2f 单位，ROI %+.2f%%" % (
        "", n, wins, st, 100.0 * st / n if n else 0))

print("\n================ 六、竞彩让球胜平负方向 ================")
sub = [r for r in recs if r["rq_p"]]
print("有竞彩让球线的场次：%d / %d" % (len(sub), len(recs)))
if sub:
    h = sum(1 for r in sub if argmax(r["rq_p"]) == r["rq_y"])
    print("模型让球方向命中：%d/%d = %.2f%%" % (h, len(sub), 100.0 * h / len(sub)))
    print("（对照：让球胜平负三项中平局约占 20-25%%，随机猜中率约 33%%）")

print("\n================ 七、数据完整性检查 ================")
print("form 剔除本场前总场次 %d，剔除后 %d" % (sum(r["form_raw_n"] for r in recs), sum(r["form_clean_n"] for r in recs)))
print("基本面层可用：V2 %d 场，V3 %d 场" % (sum(1 for r in recs if r["fu_all"]), sum(1 for r in recs if r["fu_form"])))
print("V2 融合权重均值 %.3f，V3 融合权重均值 %.3f" % (
    sum(r["wf2"] for r in recs) / len(recs), sum(r["wf3"] for r in recs) / len(recs)))
