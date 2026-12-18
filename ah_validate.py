# -*- coding: utf-8 -*-
"""亚盘大样本验证：用外部 21 万场填补现有系统最大盲区。

背景
----
现有 547 场竞彩回测里，有让球线的只有 199 场，其中 188 场是 +1（主队受让），
**负数让球线（主队让球）零覆盖**。文档里明确标注「该方向未经验证」。
外部数据集有 88,515 场负数让球线，正好补这块。

口径转换（关键）
--------------
外部数据：负数 = 主队让球
本系统  ：正数 = 主队让球（500.com 亚盘线 live_line）
→ 合并时取反：line_mine = -line_ext

验证内容
--------
一、亚盘线本身的市场校准：各让球线的实际覆盖率
二、负数线专项（盲区）：主队让球时覆盖率表现
三、模型 cover_from_dist 对照：用 欧赔 拟合 λ，算模型给的覆盖率，与实际比

注意：本数据集**没有竞彩官方赔率**，因此**不能算任何盈亏/ROI**（硬性规则第 10 条）。
这里只做概率与覆盖率验证。
"""
import sys, os, json, math, statistics, random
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


def _half(margin, line):
    """整球/半球盘结算。"""
    d = margin - line
    if abs(d) < 1e-9:
        return 0.5
    return 1.0 if d > 0 else 0.0


def settle(margin, line_mine):
    """亚洲盘结算。line_mine 用本系统口径（正数=主队让球）。

    返回 1.0 主队赢盘 / 0.5 走水 / 0.0 主队输盘（按注额加权）。

    四分之一盘（0.25/0.75/1.25…）必须拆成相邻两个半盘各半注，
    不能按单一阈值算——否则 0.25 盘在净胜球为 0 时会误判为全输，
    而正确结果应是「平手盘走水一半 + 半球盘输」= 0.25。
    """
    if abs(line_mine * 2 - round(line_mine * 2)) < 1e-9:
        return _half(margin, line_mine)          # 0.5 的倍数：整球或半球
    lo = math.floor(line_mine * 2) / 2.0          # 四分之一盘：拆两半
    hi = lo + 0.5
    return 0.5 * _half(margin, lo) + 0.5 * _half(margin, hi)


print("=" * 88)
print("亚盘大样本验证  |  外部数据集 %d 场" % len(R))
print("=" * 88)
print()

# ---------- 一、各让球线的实际覆盖率 ----------
print("一、亚盘线本身的市场校准（各让球线的实际覆盖率）")
print("-" * 88)
print("口径：line_mine = -外部线（本系统约定，正数=主队让球）")
print()
print("%-12s %-9s %-12s %-12s %-10s" % ("让球线", "场次", "主队赢盘率", "走水比例", "净胜球均值"))
print("-" * 88)

with_ah = [r for r in R if r["ac"] is not None]
byl = defaultdict(list)
for r in with_ah:
    byn = -r["ac"]                      # 口径转换
    byl[byn].append(r)

rows = []
for ln in sorted(byl):
    sub = byl[ln]
    if len(sub) < 30:
        continue
    res = [settle(r["gh"] - r["ga"], ln) for r in sub]
    win = sum(1 for x in res if x == 1.0)
    push = sum(1 for x in res if x == 0.5)
    cover = sum(res) / len(res)
    mg = statistics.mean(r["gh"] - r["ga"] for r in sub)
    rows.append((ln, len(sub), cover, push / len(res), mg))
    print("%-+12.2f %-9d %-12.2f%% %-12.2f%% %-+10.3f"
          % (ln, len(sub), cover * 100, push / len(res) * 100, mg))

print()
print("读法：让球线越深（主队让得越多），主队赢盘率应越低。")
print("      平手盘（0.00）附近应接近 50%。")
print()

# ---------- 二、负数线专项（盲区）----------
print("=" * 88)
print("二、负数让球线专项 —— 现有 547 场回测零覆盖的盲区")
print("-" * 88)
neg = [r for r in with_ah if -r["ac"] < 0]     # 本系统口径为负 = 主队受让
pos = [r for r in with_ah if -r["ac"] > 0]     # 本系统口径为正 = 主队让球
print("外部数据中：主队让球（本系统正值）%d 场，主队受让（本系统负值）%d 场" % (len(pos), len(neg)))
print()
print("现有系统盲区对应的是「主队让球」，即本系统口径的正数线。")
print()
print("%-14s %-9s %-12s" % ("分组", "场次", "主队赢盘率"))
print("-" * 88)
for lab, sub in [("主队让球（盲区）", pos), ("主队受让", neg)]:
    res = [settle(r["gh"] - r["ga"], -r["ac"]) for r in sub]
    print("%-14s %-9d %-12.2f%%" % (lab, len(sub), 100.0 * sum(res) / len(res)))
print()
print("说明：主队让球时主队赢盘率若显著低于 50%，说明让球方向存在系统性偏差，")
print("      这正是现有系统无法验证的部分。")
print()

# ---------- 三、模型 cover_from_dist 对照 ----------
print("=" * 88)
print("三、模型 cover_from_dist 对照（抽样，用欧赔拟合 λ）")
print("-" * 88)
random.seed(7)
samp = random.sample(with_ah, min(4000, len(with_ah)))
print("抽样 %d 场" % len(samp))
print()

# 预计算 (T, fr) 网格的 1X2 概率，加速反解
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
        GRID.append((lh, la, H, D, A))
print("λ 网格：%d 组" % len(GRID))


def fit_from_1x2(p):
    best = None
    for lh, la, H, D, A in GRID:
        loss = (H - p[0]) ** 2 + (D - p[1]) ** 2 + (A - p[2]) ** 2
        if best is None or loss < best[0]:
            best = (loss, lh, la)
    return best[1], best[2]


def devig(o):
    s = sum(1.0 / x for x in o)
    return [1.0 / x / s for x in o]


bins = defaultdict(lambda: [0.0, 0.0, 0])
errs = []
preds = []
acts = []
for r in samp:
    p = devig(r["od"])
    lh, la = fit_from_1x2(p)
    dist = margin_dist(dc_matrix(lh, la))
    ln = -r["ac"]
    pm = cover_from_dist(dist, ln)        # 模型给的主队赢盘概率
    act = settle(r["gh"] - r["ga"], ln)   # 实际
    errs.append(pm - act)
    preds.append(pm)
    acts.append(act)
    b = min(9, int(pm * 10))
    bins[b][0] += pm
    bins[b][1] += act
    bins[b][2] += 1

print()
print("校准表：模型预测的赢盘概率 vs 实际赢盘率")
print("%-16s %-9s %-14s %-14s %-10s" % ("预测区间", "场次", "预测均值", "实际", "偏差"))
print("-" * 88)
for b in sorted(bins):
    s, a, n = bins[b]
    if n < 20:
        continue
    pm, pa = s / n, a / n
    print("%-16s %-9d %-14.2f%% %-14.2f%% %-+10.2fpt"
          % ("%d%%-%d%%" % (b * 10, b * 10 + 10), n, pm * 100, pa * 100, (pm - pa) * 100))

print()
print("整体：预测均值 %.2f%%  实际 %.2f%%  偏差 %+.2fpt"
      % (100 * statistics.mean(preds), 100 * statistics.mean(acts),
         100 * (statistics.mean(preds) - statistics.mean(acts))))
print("RMSE：%.4f" % math.sqrt(statistics.mean(e ** 2 for e in errs)))
print()
print("读法：偏差接近 0 且各区间单调，说明模型对亚盘覆盖率的映射是校准的。")
print("      若系统性偏高/偏低，说明 cover_from_dist 在该让球线区间有偏差，需修正。")
