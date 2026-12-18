# -*- coding: utf-8 -*-
"""统一回填：一次抓取，同时回填玄学经验池与模型 A/B 日志

为什么需要这个脚本
------------------
两个日志的日期口径不同：
  gua_pool.json  用【开球日期】（周四场次 = 2026-12-18）
  intel_log.json 用【销售日期】（周四场次 = 2026-12-17）
直接用各自脚本回填会错位。本脚本一律按【场次编号 + 主客队】匹配，
与日期口径无关。

用法
----
  python fill_results.py 2026-12-17 2026-12-18
（传入 500.com 列表页日期；竞彩按销售日归档，周四场次在 12-17 页）

列语义（已交叉验证）
------------------
  clt1 / clt3 = 全场比分
  红色 X - Y  = 半场比分（不要用）
  红色 胜/平/负 = 赛果
"""
import os, sys, json, re, urllib.request, ssl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")

GUA = os.path.join(HERE, "gua_pool.json")
LOG = os.path.join(HERE, "intel_log.json")

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
       "Referer": "https://live.500.com/"}


def get(url, timeout=25):
    req = urllib.request.Request(url, headers=HDR)
    return urllib.request.urlopen(req, timeout=timeout, context=CTX).read().decode("gb18030", "ignore")


def parse_list(date):
    """抓 500.com 竞彩列表页，返回 [{no,home,away,gh,ga}]"""
    try:
        t = get("https://live.500.com/jczq.php?e=%s" % date)
    except Exception as e:
        print("  列表页 %s 失败：%s" % (date, e))
        return []
    rows = []
    for m in re.finditer(r'<tr id="a(\d+)"([^>]*)>(.*?)</tr>', t, re.S):
        body = m.group(3)
        no = re.search(r'周[一二三四五六日]\d{3}', body)
        c1 = re.search(r'class="clt1"[^>]*>(\d+)</a>', body)
        c3 = re.search(r'class="clt3"[^>]*>(\d+)</a>', body)
        teams = re.findall(r'team/\d+/">([^<]+)</a>', body)
        if no and c1 and c3 and len(teams) >= 2:
            rows.append(dict(no=no.group(0), home=teams[0], away=teams[1],
                             gh=int(c1.group(1)), ga=int(c3.group(1))))
    return rows


def _warn_unfilled(recs, label):
    """静默漏场是观察期最大的数据风险：未匹配到的记录必须显式报出来。"""
    left = [r for r in recs if r.get("gh") is None]
    if not left:
        return
    print("  [注意] %s 仍有 %d 场未回填：" % (label, len(left)))
    for r in left:
        print("      %-8s %s vs %s  （%s）" % (
            r["no"], r["home"], r["away"], r.get("date", "?")))
    print("      原因可能是：比赛延期/取消、该日期列表页未覆盖、或队名口径变化。")
    print("      未回填的场次不会计入任何统计，请勿当作「已验证」。")


def main():
    dates = sys.argv[1:]
    if not dates:
        print("用法：python fill_results.py <列表页日期> [更多日期...]")
        print("例：  python fill_results.py 2026-12-17 2026-12-18")
        return

    # 汇总所有日期的赛果，按 编号+主客 索引
    res = {}
    for d in dates:
        rows = parse_list(d)
        print("列表页 %s：解析到 %d 场完场" % (d, len(rows)))
        for r in rows:
            res[(r["no"], r["home"], r["away"])] = r

    if not res:
        print("没有抓到任何赛果，请检查日期。")
        return

    # ---------- 回填玄学经验池 ----------
    if os.path.exists(GUA):
        d = json.load(open(GUA, encoding="utf-8"))
        n = 0
        for r in d["records"]:
            if r.get("gh") is not None:
                continue
            key = (r["no"], r["home"], r["away"])
            x = res.get(key)
            if not x:
                continue
            r["gh"], r["ga"] = x["gh"], x["ga"]
            r["result"] = "主胜" if x["gh"] > x["ga"] else ("平" if x["gh"] == x["ga"] else "客胜")
            r["gua_hit"] = (r["tend"] == r["result"])
            r["model_hit"] = (r["model_dir"] == r["result"])
            sc = "%d-%d" % (x["gh"], x["ga"])
            # 方向内口径（dir_scores）
            r["score1_hit"] = (r["model_score1"] == sc)
            r["score2_hit"] = (r["model_score1"] == sc or r["model_score2"] == sc)
            # 全部比分口径（与 backtest.py 的 top1/top3 基准同口径）
            r["top1_hit"] = (r.get("top1_all") == sc)
            r["top3_hit"] = (sc in (r.get("top3_all") or []))
            n += 1
        json.dump(d, open(GUA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("玄学经验池回填 %d 场" % n)
        _warn_unfilled(d["records"], "玄学经验池")

    # ---------- 回填模型 A/B 日志 ----------
    if os.path.exists(LOG):
        recs = json.load(open(LOG, encoding="utf-8"))
        n = 0
        for r in recs:
            if r.get("gh") is not None:
                continue
            key = (r["no"], r["home"], r["away"])
            x = res.get(key)
            if not x:
                continue
            r["gh"], r["ga"] = x["gh"], x["ga"]
            r["y"] = [1 if x["gh"] > x["ga"] else 0,
                      1 if x["gh"] == x["ga"] else 0,
                      1 if x["gh"] < x["ga"] else 0]
            n += 1
        json.dump(recs, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("模型 A/B 日志回填 %d 场" % n)
        _warn_unfilled(recs, "模型 A/B 日志")

    print()
    print("回填完成。接着运行：")
    print("  python daily_compare.py   # 模型 vs 玄学 对比")
    print("  python intel.py report    # 拟合情报层最优 κ")
    print("  python pool.py report     # 玄学经验池累计")


if __name__ == "__main__":
    main()
