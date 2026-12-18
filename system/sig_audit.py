#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sig_audit.py — 统计显著性审计（补旧系统缺口）

背景
----
truth_report.py 给出的命中率 / ROI 全是裸数字。n=33 的「★★ 档命中 33.3%」
究竟是系统性失效还是随机波动，不做检验无法判断。本脚本补上这一层。

移植自 football-system-v6 的 authority_audit.py，适配本系统 SQLite 口径。

用法
----
    python3 sig_audit.py              # 全量审计（默认只算 official）
    python3 sig_audit.py --all        # 含 history 样本（会污染结论，慎用）
    python3 sig_audit.py --judge      # 只看信心档位
    python3 sig_audit.py --legs       # 只看腿级 ROI
    python3 sig_audit.py --calib      # 只看概率校准
    python3 sig_audit.py --weak       # 只看薄弱环节

口径（重要）
----
* dataset='official' 才是本系统产出，history 是外部历史数据，仅作规则校准。
  默认排除 history，避免把别人的成绩算成自己的。
* pick 字段混有「主推-2串1腿1」等非方向值，方向统计时剔除。
* conf 字段混有整数星级与「★★」字符串，统一归一化。
* p_h/p_d/p_a 存的是百分数（24.0 表示 24%），已归一化。

方法
----
1. 二项精确检验：观测命中率 vs 当时模型概率（单侧）
2. Wilson 区间：小样本下比正态近似更稳
3. bootstrap：ROI 是否显著偏离 0
4. 明确标注「不显著」——不许把噪声当信号
"""
import argparse
import math
import os
import random
import sqlite3
import sys
import time
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "predictions.db")

MIN_N = 30          # 低于此值只展示不下结论
WEAK_MIN = 15       # 薄弱环节排查的最小样本
DIRECTIONS = ("主胜", "平局", "平", "客胜")


# ---------------------------------------------------------------- 统计基础
def wilson(k, n, z=1.96):
    """Wilson 置信区间，小样本比正态近似更稳。"""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return (max(0.0, (c - half) / d), min(1.0, (c + half) / d))


def binom_sf(k, n, p):
    """P(X >= k | n, p) 单侧精确检验。纯标准库，不依赖 scipy。"""
    if n == 0:
        return 1.0
    p = min(max(p, 1e-12), 1 - 1e-12)
    tot = 0.0
    for i in range(k, n + 1):
        tot += math.comb(n, i) * (p ** i) * ((1 - p) ** (n - i))
    return min(1.0, tot)


def binom_cdf(k, n, p):
    """P(X <= k | n, p) 单侧精确检验。"""
    if n == 0:
        return 1.0
    p = min(max(p, 1e-12), 1 - 1e-12)
    tot = 0.0
    for i in range(0, k + 1):
        tot += math.comb(n, i) * (p ** i) * ((1 - p) ** (n - i))
    return min(1.0, tot)


def brier(probs, outs):
    if not probs:
        return None
    return sum((p - o) ** 2 for p, o in zip(probs, outs)) / len(probs)


def ece(probs, outs, bins=10):
    """Expected Calibration Error。"""
    if not probs:
        return None
    n = len(probs)
    bk = defaultdict(list)
    for p, o in zip(probs, outs):
        bk[min(bins - 1, int(p * bins))].append((p, o))
    err = 0.0
    for items in bk.values():
        mp = sum(x[0] for x in items) / len(items)
        mo = sum(x[1] for x in items) / len(items)
        err += (len(items) / n) * abs(mp - mo)
    return err


def sig_label(p):
    if p is None:
        return "无法检验"
    if p < 0.01:
        return "*** p<0.01"
    if p < 0.05:
        return "**  p<0.05"
    if p < 0.10:
        return "*   p<0.10"
    return "    不显著"


# ---------------------------------------------------------------- 字段归一
def norm_conf(v):
    """conf 混有整数与「★★」字符串，统一成星级整数或 None。"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).strip()
    if not s:
        return None
    if set(s) == {"★"}:
        return len(s)
    if s.isdigit():
        return int(s)
    return None


def norm_pick(v):
    """只保留纯方向，剔除「主推-2串1腿1」「弃场」等非方向值。"""
    if not v:
        return None
    s = str(v).strip()
    if s == "平":
        s = "平局"
    return s if s in DIRECTIONS else None


def pick_prob(r):
    """取首推方向对应的模型概率（0-1）。p_* 存的是百分数。"""
    pk = norm_pick(r.get("pick"))
    if not pk:
        return None
    key = {"主胜": "p_h", "平局": "p_d", "客胜": "p_a"}[pk]
    try:
        v = r.get(key)
        if v is None:
            return None
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v > 1.5:
        v /= 100.0
    return v if 0.0 < v < 1.0 else None


def is_settled(r):
    h = r.get("hit")
    try:
        return int(h) in (0, 1)
    except (TypeError, ValueError):
        return False


def hit_of(r):
    return 1 if int(r["hit"]) == 1 else 0


def load(db, include_history=False):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    c = con.cursor()
    q = "SELECT * FROM pred"
    if not include_history:
        q += " WHERE COALESCE(dataset,'official')='official'"
    c.execute(q)
    rows = [dict(r) for r in c.fetchall()]
    con.close()
    return rows


# ---------------------------------------------------------------- 审计块
def audit_judge(rows, out):
    out.append("")
    out.append("=" * 92)
    out.append("【A】信心档位 — 命中率是否显著偏离模型概率")
    out.append("=" * 92)

    bk = defaultdict(list)
    for r in rows:
        if not is_settled(r):
            continue
        p = pick_prob(r)
        if p is None:
            continue
        c = norm_conf(r.get("conf"))
        bk[c if c is not None else "未标"].append((p, hit_of(r)))

    if not bk:
        out.append("  无可用样本")
        return

    out.append("  %-8s %5s %8s %9s %9s %19s %s" % (
        "档位", "n", "命中", "模型p", "超额", "Wilson95%", "检验"))
    out.append("  " + "-" * 88)
    for k in sorted(bk.keys(), key=lambda x: (x == "未标", x if isinstance(x, int) else 0)):
        it = bk[k]
        n = len(it)
        hits = sum(o for _, o in it)
        mp = sum(p for p, _ in it) / n
        rate = hits / n
        ex = rate - mp
        lo, hi = wilson(hits, n)
        pv = binom_sf(hits, n, mp) if ex > 0 else binom_cdf(hits, n, mp)
        flag = "" if n >= MIN_N else "  [n<%d 仅展示]" % MIN_N
        label = ("★" * k) if isinstance(k, int) else k
        out.append("  %-8s %5d %7.1f%% %8.1f%% %+8.1fpp  [%4.1f%%,%5.1f%%] %s%s" % (
            label, n, 100 * rate, 100 * mp, 100 * ex, 100 * lo, 100 * hi,
            sig_label(pv), flag))


def audit_legs(rows, out):
    out.append("")
    out.append("=" * 92)
    out.append("【B】腿级 ROI — 负期望是否统计显著")
    out.append("=" * 92)

    g = defaultdict(list)
    for r in rows:
        if not is_settled(r):
            continue
        try:
            o = float(r.get("pick_odds") or 0)
        except (TypeError, ValueError):
            continue
        if o <= 0:
            continue
        # ret = 命中得回赔率，未命中归零；ROI = mean(ret) - 1
        ret = o if hit_of(r) == 1 else 0.0
        label = str(r.get("call") or "").strip() or "未标注"
        g[label].append((ret - 1.0, o))

    if not g:
        out.append("  无可用样本")
        return

    out.append("  %-14s %5s %10s %8s %14s" % ("标签", "n", "ROI", "均赔", "bootstrap p"))
    out.append("  " + "-" * 66)
    for k in sorted(g.keys()):
        v = [x[0] for x in g[k]]
        odds = [x[1] for x in g[k]]
        n = len(v)
        roi = sum(v) / n
        mo = sum(odds) / n          # 均赔 = pick_odds 的平均，与命中无关
        pv = None
        if n >= 10:
            rng = random.Random(7)
            cnt = 0
            iters = 5000
            for _ in range(iters):
                if sum(v[rng.randrange(n)] for _i in range(n)) / n <= 0:
                    cnt += 1
            pv = cnt / iters
        flag = "" if n >= MIN_N else "  [n<%d]" % MIN_N
        out.append("  %-14s %5d %+9.1f%% %8.2f %14s%s" % (
            k, n, 100 * roi, mo,
            ("p=%.4f %s" % (pv, sig_label(pv))) if pv is not None else "n太小", flag))
    out.append("")
    out.append("  注：call 字段后期才启用，「未标注」为早期数据，时期混杂，")
    out.append("      不作为系统战绩依据，只看主胜/客胜两档。")


def audit_calib(rows, out):
    out.append("")
    out.append("=" * 92)
    out.append("【C】概率校准 — 模型说 p，实际是否 p")
    out.append("=" * 92)

    probs, outs = [], []
    for r in rows:
        if not is_settled(r):
            continue
        p = pick_prob(r)
        if p is None:
            continue
        probs.append(p)
        outs.append(hit_of(r))

    n = len(probs)
    if n < 10:
        out.append("  样本 %d 不足，无法校准分析" % n)
        return

    out.append("  n = %d" % n)
    out.append("  Brier = %.4f   （三分方向随机猜约 0.6667；越低越好）" % brier(probs, outs))
    out.append("  ECE   = %.4f   （0 = 完美校准；>0.05 说明系统性偏差）" % ece(probs, outs))
    out.append("  平均预测 %.1f%%   实际命中 %.1f%%   偏差 %+.1fpp" % (
        100 * sum(probs) / n, 100 * sum(outs) / n,
        100 * (sum(outs) / n - sum(probs) / n)))
    out.append("")
    out.append("  分桶（预测概率 → 实际命中率）:")
    out.append("  %-14s %5s %10s %10s %10s" % ("桶", "n", "预测", "实际", "偏差"))
    out.append("  " + "-" * 54)
    bk = defaultdict(list)
    for p, o in zip(probs, outs):
        bk[int(p * 10) * 10].append((p, o))
    for lo in sorted(bk.keys()):
        it = bk[lo]
        mp = sum(x[0] for x in it) / len(it)
        mo = sum(x[1] for x in it) / len(it)
        flag = "" if len(it) >= MIN_N else "  [n小]"
        out.append("  %-14s %5d %9.1f%% %9.1f%% %+9.1fpp%s" % (
            "%d%%-%d%%" % (lo, lo + 10), len(it), 100 * mp, 100 * mo,
            100 * (mo - mp), flag))


def audit_weak(rows, out):
    out.append("")
    out.append("=" * 92)
    out.append("【D】薄弱环节 — 显著跑输模型预期的分组（n>=%d, p<0.10）" % WEAK_MIN)
    out.append("=" * 92)

    found = []
    dims = (
        ("方向", lambda r: norm_pick(r.get("pick"))),
        ("联赛", lambda r: (str(r.get("league") or "").strip() or None)),
        ("星级", lambda r: norm_conf(r.get("conf"))),
    )
    for dname, getter in dims:
        g = defaultdict(list)
        for r in rows:
            if not is_settled(r):
                continue
            k = getter(r)
            if k is None:
                continue
            p = pick_prob(r)
            if p is None:
                continue
            g[k].append((p, hit_of(r)))
        for k, it in g.items():
            n = len(it)
            if n < WEAK_MIN:
                continue
            hits = sum(o for _, o in it)
            mp = sum(p for p, _ in it) / n
            pv = binom_cdf(hits, n, mp)
            if pv < 0.10:
                found.append((dname, k, n, hits / n, mp, pv))

    if not found:
        out.append("  未发现显著弱势分组")
        return
    out.append("  %-6s %-16s %5s %9s %9s %-22s" % ("维度", "取值", "n", "命中", "预期", "检验"))
    out.append("  " + "-" * 78)
    for d, k, n, rate, mp, pv in sorted(found, key=lambda x: x[5]):
        lab = ("★" * k) if (d == "星级" and isinstance(k, int)) else str(k)
        out.append("  %-6s %-16s %5d %8.1f%% %8.1f%% %s" % (
            d, lab[:16], n, 100 * rate, 100 * mp,
            "p=%.4f %s" % (pv, sig_label(pv))))


def audit_provenance(rows, out):
    """p_* 来源核查——这是本审计最容易被误读的地方。

    实测结论（2026-12-18，official+已结算 83 场，249 个概率格子）：
      * p_* 与竞彩 SP 简单归一化取整吻合率 16%
      * p_* 与 power method 取整吻合率  6%
      * 三方向和恒为 100（99.9~100.1）
    即 p_* 是**外部独立概率估计**（人工录入自外部引擎/交易所），
    既不是竞彩去水值，也不是 tri_check.py 的 devig 输出。

    推论：不能用 p_* 与竞彩 SP 的差值判断「模型是否战胜市场」，
    因为两者不同源。同时 C 段的校准偏差不构成对 tri_check 的指控。
    """
    out.append("")
    out.append("=" * 92)
    out.append("【C2】p_* 来源核查 — 决定 C 段结论怎么读")
    out.append("=" * 92)

    def devig_simple(prices):
        inv = [1.0 / x for x in prices]
        s = sum(inv)
        return [100 * x / s for x in inv]

    def devig_power(prices):
        inv = [1.0 / x for x in prices]
        lo, hi = 0.2, 3.0
        for _ in range(60):
            mid = (lo + hi) / 2
            if sum(x ** mid for x in inv) > 1:
                lo = mid
            else:
                hi = mid
        k = (lo + hi) / 2
        ps = [x ** k for x in inv]
        ss = sum(ps)
        return [100 * x / ss for x in ps]

    ms = mp = tot = 0
    sums = []
    bad_rows = 0
    for r in rows:
        sp = [r.get("sp_h"), r.get("sp_d"), r.get("sp_a")]
        if not all(sp):
            continue
        try:
            sp = [float(x) for x in sp]
        except (TypeError, ValueError):
            continue
        if min(sp) <= 0:
            continue
        # p_* 三项必须齐全且为正，否则是脏数据（实测存在 p 全 0 的行）
        try:
            pv = [float(r.get("p_%s" % k) or 0) for k in ("h", "d", "a")]
        except (TypeError, ValueError):
            bad_rows += 1
            continue
        if min(pv) <= 0:
            bad_rows += 1
            continue
        s = devig_simple(sp)
        p = devig_power(sp)
        for i in range(3):
            tot += 1
            if abs(pv[i] - round(s[i])) < 0.6:
                ms += 1
            if abs(pv[i] - round(p[i])) < 0.6:
                mp += 1
        sums.append(sum(pv))

    if tot == 0:
        out.append("  无可比样本")
        return

    out.append("  可比概率格子 %d 个（已剔除 p_* 缺失/为 0 的脏行 %d 条）" % (tot, bad_rows))
    out.append("  与「竞彩 SP 简单归一化取整」吻合: %d/%d = %.0f%%" % (ms, tot, 100 * ms / tot))
    out.append("  与「tri_check power method 取整」吻合: %d/%d = %.0f%%" % (mp, tot, 100 * mp / tot))
    if sums:
        out.append("  p_h+p_d+p_a: min=%.1f max=%.1f（干净行应恒为 100）" % (min(sums), max(sums)))
    out.append("")
    if ms / tot < 0.5 and mp / tot < 0.5:
        out.append("  判定: p_* 是**外部独立概率估计**（人工录入），既非竞彩去水值，")
        out.append("        也非 tri_check.py 的 devig 输出。两者不同源。")
        out.append("")
        out.append("  因此：")
        out.append("    * C 段的校准偏差**不能**用来指控 tri_check 的概率质量")
        out.append("    * 不能用 p_* 与竞彩 SP 的差值判断「模型是否战胜市场」")
        out.append("    * 要评 tri_check 本身，须单独抓它的 devig 输出做回测")
    else:
        out.append("  判定: p_* 与某一去水口径高度吻合，可视为市场概率的重新参数化")


def audit_verdict(rows, out):
    out.append("")
    out.append("=" * 92)
    out.append("【E】总裁决")
    out.append("=" * 92)

    settled = [r for r in rows if is_settled(r)]
    n = len(settled)
    hits = sum(hit_of(r) for r in settled)
    total = len(rows)
    out.append("  总预测 %d 场，已结算 %d 场，严格命中 %d = %.1f%%" % (
        total, n, hits, 100 * hits / n if n else 0))

    if n < MIN_N:
        out.append("  ⚠ 样本 n=%d < %d，任何结论都不成立，只作趋势观察" % (n, MIN_N))
        out.append("  ⚠ 距离「可下结论」还差 %d 场" % (MIN_N - n))
    out.append("")
    out.append("  铁律：")
    out.append("  1. 命中率高 ≠ 有 edge，必须过显著性检验")
    out.append("  2. p >= 0.05 的差异一律视为噪声，不许据此改规则")
    out.append("  3. 竞彩 EV 天花板约 0.98（1,875 场实测 0 条 EV>=1），")
    out.append("     本审计推翻不了这个结构性结论")
    out.append("  4. dataset='history' 是外部数据，不计入本系统战绩")
    out.append("  5. 结论变了先改文档，再改话术")


def main():
    ap = argparse.ArgumentParser(description="统计显著性审计")
    ap.add_argument("--all", action="store_true", help="含 history 样本（污染结论，慎用）")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--legs", action="store_true")
    ap.add_argument("--calib", action="store_true")
    ap.add_argument("--weak", action="store_true")
    ap.add_argument("--prov", action="store_true", help="只看 p_* 来源核查")
    args = ap.parse_args()

    if not os.path.isfile(DB):
        sys.stderr.write("数据库不存在: %s\n" % DB)
        return 2

    rows = load(DB, include_history=args.all)

    out = []
    out.append("=" * 92)
    out.append("统计显著性审计  ·  %s" % time.strftime("%Y-%m-%d %H:%M"))
    out.append("样本口径: %s" % ("全部（含 history）" if args.all else "仅 official（本系统产出）"))
    out.append("门槛 MIN_N = %d；低于此值只展示不下结论" % MIN_N)
    out.append("=" * 92)

    sel = args.judge or args.legs or args.calib or args.weak
    if not sel or args.judge:
        audit_judge(rows, out)
    if not sel or args.legs:
        audit_legs(rows, out)
    if not sel or args.calib:
        audit_calib(rows, out)
    if not sel or args.weak:
        audit_weak(rows, out)
    if not sel or args.prov:
        audit_provenance(rows, out)
    if not sel:
        audit_verdict(rows, out)

    out.append("")
    sys.stdout.write("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
