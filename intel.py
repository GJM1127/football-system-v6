# -*- coding: utf-8 -*-
"""
情报层（伤停/战意/轮换/赛程）——规则驱动、可证伪

设计要点
--------
1. 情报项 → 固定影响值（先验），不再手工设乘数。值和理由必须对得上。
2. 情报层直接作用在【市场层 λ】上，不再挂在基本面 λ 上。
3. 引入折扣系数 κ：市场已定价的部分不应重复计入。
   λ_final = λ_market * mult ** κ
   κ=0 表示市场已完全定价（情报无价值）；κ=1 表示完全未定价。
4. κ 是本层唯一可学习参数，由 A/B 日志拟合得出。κ 拟合不出来，本层就该废弃。

A/B 日志
--------
每场在开赛前同时记录 κ=0 与 κ=κ0 两个概率，赛后再回填结果。
这样才能做配对比较，直接回答"情报层到底加不加分"。
"""
import json, os, math, sys

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------- 情报类型与固定影响值（先验，未经回测验证） ----------
# kind: att=影响该队进攻  def=影响该队防守(对方进球增加)  both=两者都影响
INTEL = {
    "射手缺阵": ("att",  0.88, "队内头号射手缺阵"),
    "核心缺阵": ("att",  0.93, "核心组织者/中场核心缺阵"),
    "门将缺阵": ("def",  1.06, "主力门将缺阵"),
    "后防缺阵": ("def",  1.07, "2名以上主力后卫缺阵"),
    "人数伤缺": ("both", 0.97, "5人以上伤缺，阵容厚度受损"),
    "已锁定":   ("both", 0.92, "已锁定名次，无欲无求"),
    "轮换":     ("both", 0.90, "明确大幅轮换"),
    "必胜":     ("both", 1.05, "必须取胜才能出线/保级"),
    "赛程密":   ("both", 0.96, "3天内第2场"),
    "赛程极密": ("both", 0.93, "5天内第3场"),
    "大赛在即": ("both", 0.96, "4-6天内有更重要的杯赛/关键战"),
    "休战长":   ("both", 0.94, "联赛间歇/休战30天以上"),
    "状态火":   ("att",  1.06, "近10场胜率≥80%"),
    "状态冷":   ("both", 0.95, "近10场胜率≤20%"),
    "伤愈复出": ("both", 1.04, "多名主力伤愈复出"),
}
KAPPA0 = 0.5          # 初始折扣系数（先验）
LOG_PATH = os.path.join(HERE, "intel_log.json")
ITEMS_PATH = os.path.join(HERE, "intel_items.json")


def aggregate(items):
    """把情报项聚合成四个乘数。同一类型多条按连乘叠加。"""
    agg = dict(att_h=1.0, def_h=1.0, att_a=1.0, def_a=1.0)
    for it in items:
        t = it.get("type")
        if t not in INTEL:
            raise KeyError("未知情报类型：%s（可用：%s）" % (t, "、".join(INTEL)))
        kind, mult, _ = INTEL[t]
        home = it.get("team") == "home"
        if kind in ("att", "both"):
            agg["att_h" if home else "att_a"] *= mult
        if kind in ("def", "both"):
            agg["def_h" if home else "def_a"] *= mult
    return agg


def apply_intel(lh, la, agg, kappa=KAPPA0):
    """情报层作用在市场 λ 上。κ 为未定价折扣。"""
    if kappa == 0:
        return lh, la
    mh = agg["att_h"] * agg["def_a"]      # 主队进攻 × 客队防守漏洞
    ma = agg["att_a"] * agg["def_h"]
    return lh * (mh ** kappa), la * (ma ** kappa)


def describe(items):
    """生成可读说明。"""
    out = []
    for it in items:
        kind, mult, desc = INTEL[it["type"]]
        side = "主队" if it.get("team") == "home" else "客队"
        out.append("%s%s（%s，%s）" % (side, desc, it["type"], it.get("note", "")))
    return "；".join(out)


# ---------- A/B 日志 ----------
def _load():
    if os.path.exists(LOG_PATH):
        return json.load(open(LOG_PATH, encoding="utf-8"))
    return []


def _save(recs):
    json.dump(recs, open(LOG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def log_add(entries):
    """写入一批赛前记录。entries: [{no,fid,date,league,home,away,lh_m,la_m,items}, ...]
    写入时同时存下 κ=0 与 κ=KAPPA0 的概率，赛后再回填结果。"""
    sys.path.insert(0, HERE)
    from model3_head import dc_matrix, probs
    recs = _load()
    have = {r["no"] for r in recs}
    added = 0
    for e in entries:
        if e["no"] in have:
            continue
        agg = aggregate(e["items"])
        lh0, la0 = e["lh_m"], e["la_m"]
        lh1, la1 = apply_intel(lh0, la0, agg, KAPPA0)
        p0 = probs(dc_matrix(lh0, la0))
        p1 = probs(dc_matrix(lh1, la1))
        recs.append(dict(
            no=e["no"], fid=e.get("fid"), date=e.get("date"),
            kickoff_date=e.get("kickoff_date"),
            league=e.get("league"), home=e.get("home"), away=e.get("away"),
            lh_m=lh0, la_m=la0, agg=agg, items=e["items"],
            kappa0=KAPPA0, p_base=[round(x, 6) for x in p0],
            p_intel=[round(x, 6) for x in p1],
            gh=None, ga=None, y=None))
        added += 1
    _save(recs)
    return added


def log_fill(date, results):
    """回填赛果。results: {no: (gh, ga)}

    date 必须是【期号日/销售日】（与 500.com 列表页 e 参数、gua_pool.json 的 date 同口径），
    不是开球日。2026-12-18 前两个日志的 date 含义不同，已统一为期号日。
    """
    recs = _load()
    n = 0
    for r in recs:
        if r["date"] != date or r["gh"] is not None:
            continue
        if r["no"] not in results:
            continue
        gh, ga = results[r["no"]]
        r["gh"], r["ga"] = gh, ga
        r["y"] = [1 if gh > ga else 0, 1 if gh == ga else 0, 1 if gh < ga else 0]
        n += 1
    _save(recs)
    return n


def _metrics(recs, key):
    b = ll = 0.0
    hit = 0
    for r in recs:
        p, y = r[key], r["y"]
        b += sum((p[k] - y[k]) ** 2 for k in range(3))
        ll -= sum(y[k] * math.log(max(p[k], 1e-9)) for k in range(3))
        if p.index(max(p)) == y.index(1):
            hit += 1
    n = len(recs)
    return hit / n * 100, b / n, ll / n


def log_report(kappa_grid=None):
    """配对比较：κ=0（无情报）vs 各 κ。返回最优 κ。"""
    sys.path.insert(0, HERE)
    from model3_head import dc_matrix, probs
    recs = [r for r in _load() if r["y"] is not None]
    if not recs:
        print("尚无已回填赛果的记录（%d 条待回填）" % len(_load()))
        return None
    n = len(recs)
    print("已回填赛果：%d 场" % n)
    a, b, l = _metrics(recs, "p_base")
    print("κ=0.00（不用情报）  命中 %5.2f%%  Brier %.4f  LogLoss %.4f" % (a, b, l))
    base_ll = l
    if kappa_grid is None:
        kappa_grid = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0]
    best = (l, 0.0)
    for k in kappa_grid:
        ll = 0.0
        hit = 0
        br = 0.0
        for r in recs:
            lh, la = apply_intel(r["lh_m"], r["la_m"], r["agg"], k)
            p = probs(dc_matrix(lh, la))
            y = r["y"]
            br += sum((p[i] - y[i]) ** 2 for i in range(3))
            ll -= sum(y[i] * math.log(max(p[i], 1e-9)) for i in range(3))
            if p.index(max(p)) == y.index(1):
                hit += 1
        ll /= n
        br /= n
        print("κ=%.2f              命中 %5.2f%%  Brier %.4f  LogLoss %.4f  (ΔLogLoss %+.4f)"
              % (k, hit / n * 100, br, ll, ll - base_ll))
        if ll < best[0]:
            best = (ll, k)
    print()
    print("最优 κ = %.2f，LogLoss %.4f（κ=0 为 %.4f）" % (best[1], best[0], base_ll))
    print("判定：最优 κ 落在 0 附近 → 情报层无价值，应当废弃" if best[1] <= 0.1
          else "判定：最优 κ 明显大于 0 → 情报层有增量，按该 κ 使用")

    # ---------- 与 547 场回测基准对比 ----------
    BENCH = dict(hit=53.20, brier=0.5760, logloss=0.9678)
    a0, b0, l0 = _metrics(recs, "p_base")
    print()
    print("=" * 72)
    print("与 547 场回测基准对比（判断预测精准度在进步还是退步）")
    print("=" * 72)
    print("%-22s %-12s %-12s %-12s" % ("指标", "本轮累计", "回测基准", "差"))
    print("-" * 72)
    print("%-22s %-12s %-12s %-12s" % ("方向命中率", "%.2f%%" % a0, "%.2f%%" % BENCH["hit"],
                                        "%+.2fpt" % (a0 - BENCH["hit"])))
    print("%-22s %-12s %-12s %-12s" % ("Brier", "%.4f" % b0, "%.4f" % BENCH["brier"],
                                        "%+.4f" % (b0 - BENCH["brier"])))
    print("%-22s %-12s %-12s %-12s" % ("LogLoss", "%.4f" % l0, "%.4f" % BENCH["logloss"],
                                        "%+.4f" % (l0 - BENCH["logloss"])))
    print()
    if n < 50:
        print("⚠ 累计仅 %d 场，命中率的随机波动约 ±%.1fpt（1.96×标准误），" % (n, 196 * (0.5 / n ** 0.5)))
        print("  此时与基准的差距没有参考意义。至少攒到 100 场再判断。")
    else:
        se = 196 * (0.5 / n ** 0.5)
        d = a0 - BENCH["hit"]
        if abs(d) < se:
            print("命中率与基准差距 %+.2fpt，在随机波动（±%.1fpt）内 → 未见进步也未见退步。" % (d, se))
        elif d > 0:
            print("命中率高于基准 %+.2fpt，超出随机波动 → 预测精准度有提升。" % d)
        else:
            print("命中率低于基准 %+.2fpt，超出随机波动 → 预测精准度在退步，需排查。" % d)
    return best[1]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "report":
        log_report()
    elif cmd == "add":
        items = json.load(open(ITEMS_PATH, encoding="utf-8"))
        print("新增 %d 条" % log_add(items))
    elif cmd == "types":
        for t, (kind, m, d) in INTEL.items():
            print("%-6s %-5s %-5.2f  %s" % (t, kind, m, d))
