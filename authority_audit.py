# -*- coding: utf-8 -*-
"""权威性体检：模型到底有没有超越市场的独立价值？

判据（不可回避）：
  1. Brier / LogLoss 必须优于市场去水基线 V0，否则模型是装饰
  2. 模型与市场方向分歧时，模型胜率必须 > 50%，否则模型是噪音
  3. 校准误差 ECE 必须低，否则概率不可信
  4. 比分 / 大小球 / 让球各子项单独算，不许用主项掩盖
"""
import json, math, os, random, sys
sys.stdout.reconfigure(encoding="utf-8")
random.seed(20261218)

def binom_sf(k, n, p):
    """P(X >= k) under Binomial(n,p)，精确二项检验"""
    return sum(math.comb(n, i) * p**i * (1-p)**(n-i) for i in range(k, n+1))
HERE = os.path.dirname(os.path.abspath(__file__))
_ALL = json.load(open(os.path.join(HERE, "backtest_raw.json"), encoding="utf-8"))
# 过滤竞彩未开胜平负盘的场次（赔率含 0，悬殊场次竞彩不开盘），无法参与概率评估
R = [r for r in _ALL if r.get("bo") and min(r["bo"]) > 1.0 and r.get("y")]
N = len(R)
print("样本过滤：总 %d 场 → 剔除未开盘 %d 场 → 有效 %d 场" % (len(_ALL), len(_ALL) - N, N))

def devig(bo):
    """竞彩官方赔率去水 → 隐含概率"""
    raw = [1.0 / o for o in bo]
    s = sum(raw)
    return [x / s for x in raw]

def brier(p, y):
    return sum((p[i] - y[i]) ** 2 for i in range(3))

def logloss(p, y):
    p = [min(max(x, 1e-6), 1 - 1e-6) for x in p]
    return -sum(y[i] * math.log(p[i]) for i in range(3))

def ece(ps, ys, bins=10):
    """期望校准误差：按最大概率分桶，比较预测均值与实际频率"""
    buck = {}
    for p, y in zip(ps, ys):
        i = max(range(3), key=lambda k: p[k])
        b = min(int(p[i] * bins), bins - 1)
        buck.setdefault(b, []).append((p[i], y[i]))
    tot = 0.0
    for b, lst in buck.items():
        if not lst:
            continue
        mp = sum(x[0] for x in lst) / len(lst)
        ma = sum(x[1] for x in lst) / len(lst)
        tot += len(lst) / len(ps) * abs(mp - ma)
    return tot

def acc(ps, ys):
    hit = sum(1 for p, y in zip(ps, ys) if max(range(3), key=lambda k: p[k]) == max(range(3), key=lambda k: y[k]))
    return hit / len(ps)

# 构造各口径概率
Y   = [r["y"] for r in R]
V0  = [devig(r["bo"]) for r in R]          # 市场去水基线
V1  = [r["p1"] for r in R]                 # 模型市场层
V2  = [r["p2"] for r in R]                 # 模型+基本面(全)
V3  = [r["p3"] for r in R]                 # 模型+基本面(仅近期)

print("=" * 78)
print("权威性体检 · 547 场竞彩回测样本")
print("=" * 78)

print("\n【一】概率质量：模型必须优于市场基线才算有存在意义")
print("  %-26s %8s %8s %8s %8s" % ("口径", "Brier↓", "LogLoss↓", "准确率↑", "ECE↓"))
print("  " + "-" * 74)
res = {}
for name, P in [("V0 市场去水基线", V0), ("V1 模型市场层", V1),
                ("V2 模型+基本面(全)", V2), ("V3 模型+基本面(近期)", V3)]:
    b = sum(brier(p, y) for p, y in zip(P, Y)) / N
    l = sum(logloss(p, y) for p, y in zip(P, Y)) / N
    a = acc(P, Y)
    e = ece(P, Y)
    res[name] = (b, l, a, e)
    print("  %-26s %8.4f %8.4f %7.2f%% %8.4f" % (name, b, l, a * 100, e))

b0, l0, a0, e0 = res["V0 市场去水基线"]
print("\n  关键判据（V1 对比 V0）：")
print("    Brier   %+.4f  %s" % (res["V1 模型市场层"][0] - b0,
      "模型更优" if res["V1 模型市场层"][0] < b0 else "模型更差"))
print("    LogLoss %+.4f  %s" % (res["V1 模型市场层"][1] - l0,
      "模型更优" if res["V1 模型市场层"][1] < l0 else "模型更差"))
print("    准确率  %+.2fpt %s" % ((res["V1 模型市场层"][2] - a0) * 100,
      "模型更优" if res["V1 模型市场层"][2] > a0 else "模型更差"))

print("\n【二】独立价值：模型与市场方向分歧时谁对？（唯一能证明模型有增量的地方）")
print("  零假设 H0：模型在分歧场次上与市场无差别（胜率 50%）")
def disagree(P_model):
    tot = m_right = k_right = 0
    for p, v, y in zip(P_model, V0, Y):
        im = max(range(3), key=lambda k: p[k])
        ik = max(range(3), key=lambda k: v[k])
        if im == ik:
            continue
        tot += 1
        ia = max(range(3), key=lambda k: y[k])
        if im == ia: m_right += 1
        if ik == ia: k_right += 1
    return tot, m_right, k_right

for name, P in [("V1 模型市场层", V1), ("V2 模型+基本面(全)", V2)]:
    tot, mr, kr = disagree(P)
    if tot == 0:
        print("  %s: 与市场方向零分歧 —— 模型完全复制市场" % name)
        continue
    dec = mr + kr  # 可判定场次（都错的场次无信息）
    pv = binom_sf(mr, dec, 0.5) if dec else 1.0
    print("  %s" % name)
    print("    分歧 %d 场（占 %.1f%%）：模型对 %d / 市场对 %d / 都错 %d" % (tot, tot/N*100, mr, kr, tot-dec))
    print("    可判定 %d 场，模型胜率 %.1f%%，单侧 p = %.4f → %s" % (
        dec, mr/dec*100 if dec else 0, pv,
        "显著（模型确有增量）" if pv < 0.05 else "**不显著，无法排除随机**"))

# Brier 改进的配对 bootstrap 显著性
d = [sum((v1[i]-y[i])**2 for i in range(3)) - sum((v0[i]-y[i])**2 for i in range(3))
     for v1, v0, y in zip(V1, V0, Y)]
mean_d = sum(d) / N
B = 10000
cnt = sum(1 for _ in range(B) if sum(random.choice(d) for _ in range(N)) / N >= 0)
pv_b = cnt / B
print("\n  Brier 改进显著性（配对 bootstrap 10000 次）：")
print("    V1 相对 V0 均值差 %+.5f（负数=模型更优），p = %.4f → %s" % (
    mean_d, pv_b, "**显著**" if pv_b < 0.05 else "不显著"))

print("\n【三】比分预测（难度极高，单一比分基准约 8-14%）")
t1 = sum(1 for r in R if r["top1"] == r["score"])
t3 = sum(1 for r in R if r["score"] in r["top3"])
print("  top1 命中 %d/%d = %.2f%%" % (t1, N, t1 / N * 100))
print("  top3 命中 %d/%d = %.2f%%" % (t3, N, t3 / N * 100))

print("\n【四】大小球（实际进球 vs 预测）")
ov = [r for r in R if r.get("actual_over") is not None and r.get("over_p") is not None]
if ov:
    hit = sum(1 for r in ov if (r["over_p"] >= 0.5) == (r["actual_over"] == 1))
    print("  样本 %d 场，方向命中 %.2f%%" % (len(ov), hit / len(ov) * 100))
    print("  （50%% 基准线，超过才有价值）")

print("\n【五】校准明细（最大概率分桶：预测 vs 实际）")
print("  %-14s %8s %10s %10s %8s" % ("概率区间", "场数", "预测均值", "实际频率", "偏差"))
print("  " + "-" * 74)
buck = {}
for p, y in zip(V1, Y):
    i = max(range(3), key=lambda k: p[k])
    b = min(int(p[i] * 10), 9)
    buck.setdefault(b, []).append((p[i], y[i]))
for b in sorted(buck):
    lst = buck[b]
    mp = sum(x[0] for x in lst) / len(lst)
    ma = sum(x[1] for x in lst) / len(lst)
    print("  %2d0%%-%2d0%%      %8d %9.1f%% %9.1f%% %+7.1fpt" %
          (b, b + 1, len(lst), mp * 100, ma * 100, (mp - ma) * 100))

print("\n" + "=" * 78)
print("结论见下方判定")
print("=" * 78)

# ---------- 6. 大小球：已证伪，禁止用于方向判断 ----------
print("\n【六】大小球（已证伪，仅存档）")
ov = [r for r in R if r.get("actual_over") is not None and r.get("over_p") is not None
      and r.get("tot_line") is not None and r.get("lh_m") is not None]
if ov:
    n = len(ov)
    base = sum(1 for r in ov if r["actual_over"] == 1) / n
    hit = sum(1 for r in ov if (r["over_p"] >= 0.5) == (r["actual_over"] == 1)) / n
    lam = sum(r["lh_m"] + r["la_m"] for r in ov) / n
    real = sum(r["gh"] + r["ga"] for r in ov) / n
    var = sum((r["gh"] + r["ga"] - real) ** 2 for r in ov) / n
    print("  样本 %d 场，模型方向命中 %.2f%%，全猜大球基准 %.2f%%" % (n, hit * 100, base * 100))
    print("  模型 λ 均值 %.3f / 实际总进球均值 %.3f（低估 %.3f）" % (lam, real, real - lam))
    print("  实际方差 %.3f / 泊松假定 %.3f → 方差/均值 %.3f（过离散）" % (var, lam, var / real))
    print("  已验证：泊松放大 λ、负二项修正离散度，命中率均不超过基准")
    print("  判定：**大小球信号无预测价值，禁止用于方向判断与二串一**")

print("\n" + "=" * 78)
print("审计结束")
print("=" * 78)
