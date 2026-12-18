# -*- coding: utf-8 -*-
"""外部全集深度验证：四个此前未做的项目。

一、比分层：首选 / 前三比分命中率（现有基准 10.60% / 28.88% 仅来自 547 场）
二、大小球：over_p 概率校准（文档因命中率 47.84% 决定不输出方向，但概率本身未验证）
三、联赛特异性：全局 rho=-0.08 是否对各联赛都合适
四、lambda 拟合方法：加亚盘约束是否真的改善拟合（fit_market 的 az 参数）
"""
import sys, os, json, math, random, statistics
from collections import defaultdict
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

src = open(os.path.join(HERE, "model3.py"), encoding="utf-8").read()
NS = {"__file__": os.path.join(HERE, "model3.py"), "__name__": "h"}
exec(compile(src[:src.index("# ---------- 主流程 ----------")], "h", "exec"), NS)
dc_matrix = NS["dc_matrix"]
margin_dist = NS["margin_dist"]
cover_from_dist = NS["cover_from_dist"]
MAXG = NS["MAXG"]

R = json.load(open(os.path.join(HERE, "ext_hist.json"), encoding="utf-8"))
random.seed(11)

# ---------- 预计算 lambda 网格（连净胜球分布一起存，避免重复算 dc_matrix）----------
GRID = []
for Ti in range(20, 116):
    T = Ti * 0.05
    for fi in range(10, 96):
        fr = fi * 0.01
        lh, la = T * fr, T * (1 - fr)
        if lh < 0.10 or la < 0.10:
            continue
        M = dc_matrix(lh, la)
        dist = margin_dist(M)
        H = sum(dist[MAXG + 1:]); D = dist[MAXG]; A = sum(dist[:MAXG])
        GRID.append((lh, la, H, D, A, dist))
print("lambda 网格：%d 组（已预存净胜球分布）" % len(GRID))


def devig(o):
    s = sum(1.0 / x for x in o)
    return [1.0 / x / s for x in o]


def fit_1x2(p):
    best = None
    for lh, la, H, D, A, _ in GRID:
        loss = (H - p[0]) ** 2 + (D - p[1]) ** 2 + (A - p[2]) ** 2
        if best is None or loss < best[0]:
            best = (loss, lh, la)
    return best[1], best[2]


def fit_1x2_ah(p, line_mine, p_cover):
    """带亚盘约束的拟合（与 fit_market 的 az 参数同口径）。

    复用预存的 dist，不重算 dc_matrix —— 否则 3000 场 × 8202 格会超时。
    """
    best = None
    for lh, la, H, D, A, dist in GRID:
        loss = ((H - p[0]) ** 2 + (D - p[1]) ** 2 + (A - p[2]) ** 2
                + 0.050 * (cover_from_dist(dist, line_mine) - p_cover) ** 2)
        if best is None or loss < best[0]:
            best = (loss, lh, la)
    return best[1], best[2]


def flat_scores(M):
    out = []
    for i in range(MAXG + 1):
        for j in range(MAXG + 1):
            out.append((M[i][j], "%d-%d" % (i, j)))
    out.sort(reverse=True)
    return out


# 抽样（拟合较慢，取 8000 场）
SAMP = random.sample(R, 8000)
print("抽样：%d 场" % len(SAMP))
print()

# ================= 一、比分层 =================
print("=" * 88)
print("一、比分层验证（现有基准：首选 10.60% / 前三 28.88%，仅来自 547 场）")
print("-" * 88)
t1 = t3 = t5 = 0
for r in SAMP:
    p = devig(r["od"])
    lh, la = fit_1x2(p)
    fl = flat_scores(dc_matrix(lh, la))
    sc = "%d-%d" % (r["gh"], r["ga"])
    if fl[0][1] == sc:
        t1 += 1
    if sc in [x[1] for x in fl[:3]]:
        t3 += 1
    if sc in [x[1] for x in fl[:5]]:
        t5 += 1
n = len(SAMP)
print("  首选比分   %5d / %d = %6.2f%%   （547 场基准 10.60%%）" % (t1, n, 100.0 * t1 / n))
print("  前三比分   %5d / %d = %6.2f%%   （547 场基准 28.88%%）" % (t3, n, 100.0 * t3 / n))
print("  前五比分   %5d / %d = %6.2f%%" % (t5, n, 100.0 * t5 / n))
se1 = math.sqrt(0.106 * 0.894 / n)
print()
print("  首选比分 95%% CI：%.2f%% ~ %.2f%%" % (100 * (t1 / n - 1.96 * se1), 100 * (t1 / n + 1.96 * se1)))
print("  读法：若与 547 场基准差异超出 CI，说明小样本基准有偏。")
print()

# ================= 二、大小球校准 =================
print("=" * 88)
print("二、大小球概率校准（同口径：条件概率 vs 条件概率）")
print("-" * 88)
print("方法：以模型预测的总进球期望为线，检验 over/under 概率是否校准")
print("口径：线取最近的 0.5 倍数。整球线（2.0/3.0/4.0）会有走水，")
print("      统计实际大球率时必须排除走水场次，此时模型概率也必须换算成条件概率：")
print("          over_p_cond = over_p / (1 - push_p)")
print("      直接拿无条件 over_p 去比「排除走水后的实际大球率」会得到假偏差。")
print("      （审计实测：整球线因此产生过 -16.79pt 的假偏差，换算后仅 -0.64pt）")
print()
bins = defaultdict(lambda: [0.0, 0.0, 0])
bins_whole = defaultdict(lambda: [0.0, 0.0, 0])
for r in SAMP:
    p = devig(r["od"])
    lh, la = fit_1x2(p)
    tot = lh + la
    line = round(tot * 2) / 2.0          # 取最近的半球线
    M = dc_matrix(lh, la)
    over_p = sum(M[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i + j > line)
    push_p = sum(M[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i + j == line)
    if (r["gh"] + r["ga"]) == line:
        continue                        # 走水场次不计入（实际结算退本金）
    denom = 1.0 - push_p
    if denom <= 1e-9:
        continue
    over_c = over_p / denom             # 条件概率，同口径
    actual_over = 1.0 if (r["gh"] + r["ga"]) > line else 0.0
    b = min(9, int(over_c * 10))
    bins[b][0] += over_c
    bins[b][1] += actual_over
    bins[b][2] += 1
    is_whole = abs(line - round(line)) < 1e-9
    tgt = bins_whole if is_whole else bins
    tgt[b][0] += over_c
    tgt[b][1] += actual_over
    tgt[b][2] += 1

print("%-14s %-9s %-14s %-14s %-10s" % ("预测区间", "场次", "预测均值", "实际大球率", "偏差"))
print("-" * 88)
allp, alla, alln = 0.0, 0.0, 0
for b in sorted(bins):
    s, a, c = bins[b]
    if c < 30:
        continue
    allp += s; alla += a; alln += c
    print("%-14s %-9d %-14.2f%% %-14.2f%% %-+10.2fpt"
          % ("%d%%-%d%%" % (b * 10, b * 10 + 10), c, 100 * s / c, 100 * a / c, 100 * (s - a) / c))
print()
print("  整体：预测 %.2f%%  实际 %.2f%%  偏差 %+.2fpt  （n=%d）"
      % (100 * allp / alln, 100 * alla / alln, 100 * (allp - alla) / alln, alln))
print()
print("  按盘口类型拆分：")
print("  %-12s %-9s %-14s %-14s %-10s" % ("盘口", "场次", "预测均值", "实际大球率", "偏差"))
for label, d in (("半球线", bins), ("整球线", bins_whole)):
    s = sum(v[0] for v in d.values()); a = sum(v[1] for v in d.values()); c = sum(v[2] for v in d.values())
    if c == 0:
        continue
    print("  %-12s %-9d %-14.2f%% %-14.2f%% %-+10.2fpt"
          % (label, c, 100 * s / c, 100 * a / c, 100 * (s - a) / c))
print()
print("  读法：偏差接近 0 说明 over_p 公式无系统性缺陷。")
print("        但注意：模型用大小球盘口约束 lambda（fit_market 的 T0），")
print("        所以 over_p 必然贴近市场定价，区分度天然很低。")
print("        是否输出大小球取决于区分度，不是取决于校准。")
print()

# ================= 三、联赛特异性 =================
print("=" * 88)
print("三、联赛特异性：全局 rho=-0.08 对各联赛是否合适")
print("-" * 88)
print("方法：各联赛分别统计实际平局率，与模型预测平局率比")
print()
lg = defaultdict(lambda: [0, 0.0, 0.0])
for r in SAMP:
    p = devig(r["od"])
    lh, la = fit_1x2(p)
    M = dc_matrix(lh, la)
    pd = sum(M[i][i] for i in range(MAXG + 1))
    ad = 1.0 if r["gh"] == r["ga"] else 0.0
    lg[r["lg"]][0] += 1
    lg[r["lg"]][1] += pd
    lg[r["lg"]][2] += ad

print("%-14s %-8s %-14s %-14s %-10s" % ("联赛", "场次", "预测平局率", "实际平局率", "偏差"))
print("-" * 88)
rows = []
for k, (c, sp, sa) in lg.items():
    if c < 150:
        continue
    rows.append((abs(sp - sa) / c, k, c, sp / c, sa / c))
rows.sort(reverse=True)
for _, k, c, sp, sa in rows[:18]:
    print("%-14s %-8d %-14.2f%% %-14.2f%% %-+10.2fpt" % (k, c, 100 * sp, 100 * sa, 100 * (sp - sa)))
print()
print("  读法：偏差大的联赛说明全局 rho 对它不合适，可能需要联赛专属参数。")
print("        平局率是 Dixon-Coles 里 rho 影响最大的量。")
print()

# ================= 四、lambda 拟合方法 =================
print("=" * 88)
print("四、lambda 拟合方法：加亚盘约束是否真的改善拟合")
print("-" * 88)
withah = [r for r in R if r["ac"] is not None]
S2 = random.sample(withah, min(2000, len(withah)))
print("抽样 %d 场（需同时有欧赔与亚盘）" % len(S2))
print()

b_no = b_ah = 0.0
ll_no = ll_ah = 0.0
for r in S2:
    p = devig(r["od"])
    y = r["y"]
    ln = -r["ac"]                      # 口径转换：外部负数=主让 → 本系统正数=主让

    lh1, la1 = fit_1x2(p)
    M1 = dc_matrix(lh1, la1)
    pr1 = [sum(M1[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i > j),
           sum(M1[i][i] for i in range(MAXG + 1)),
           sum(M1[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i < j)]

    # 亚盘隐含覆盖率：外部数据无水位，用 0.5 中性假设先测结构效应
    lh2, la2 = fit_1x2_ah(p, ln, 0.5)
    M2 = dc_matrix(lh2, la2)
    pr2 = [sum(M2[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i > j),
           sum(M2[i][i] for i in range(MAXG + 1)),
           sum(M2[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i < j)]

    b_no += sum((pr1[k] - y[k]) ** 2 for k in range(3))
    b_ah += sum((pr2[k] - y[k]) ** 2 for k in range(3))
    ll_no -= sum(y[k] * math.log(max(pr1[k], 1e-9)) for k in range(3))
    ll_ah -= sum(y[k] * math.log(max(pr2[k], 1e-9)) for k in range(3))

nn = len(S2)
print("  仅欧赔拟合      Brier %.5f   LogLoss %.5f" % (b_no / nn, ll_no / nn))
print("  欧赔+亚盘(中性) Brier %.5f   LogLoss %.5f" % (b_ah / nn, ll_ah / nn))
print("  差值            Brier %+.5f   LogLoss %+.5f" % (b_ah / nn - b_no / nn, ll_ah / nn - ll_no / nn))
print()
print("  注意：此处亚盘隐含覆盖率用 0.5 中性假设（外部数据未保留水位），")
print("        因此只能测「结构效应」，不能测真实约束强度。")
print("        若加入中性约束反而变差，说明 0.5 假设有害；真实水位下结论可能不同。")
