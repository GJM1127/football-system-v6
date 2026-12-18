# -*- coding: utf-8 -*-
"""竞彩官方四盘口抓取器。

用法：python fetch_jc.py            抓取并合并写盘，打印变动
      python fetch_jc.py --dry      只抓取打印，不写盘

合并规则（重要）：
  官方接口**只返回在售场次**，已完场的场次不在返回里。
  所以必须与旧 jc_official.json 合并：新数据覆盖在售场次，已完场场次保留旧值。
  直接覆盖会丢掉已完场场次，导致后续按场次编号匹配失败。
"""
import json, os, ssl, sys, urllib.request, datetime
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "jc_official.json")

HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
       "Referer": "https://www.sporttery.cn/", "Origin": "https://www.sporttery.cn/"}
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
URL = "https://webapi.sporttery.cn/gateway/jc/football/getMatchCalculatorV1.qry?poolCode=%s&channel=c"
POOLS = ["had", "hhad", "crs", "ttg"]

def fetch(pool):
    req = urllib.request.Request(URL % pool, headers=HDR)
    raw = urllib.request.urlopen(req, timeout=30, context=CTX).read().decode("utf-8")
    d = json.loads(raw)
    out = {}
    for g in d.get("value", {}).get("matchInfoList", []):
        for s in g.get("subMatchList", []):
            out[s["matchNumStr"]] = s
    return out

def main():
    dry = "--dry" in sys.argv
    old = {}
    if os.path.isfile(OUT):
        old = json.load(open(OUT, encoding="utf-8"))

    got = {}
    for p in POOLS:
        try:
            got[p] = fetch(p)
            print("  %-5s 抓到 %d 场" % (p, len(got[p])))
        except Exception as e:
            print("  %-5s 失败: %s" % (p, e))
            got[p] = {}

    if not got.get("had"):
        print("\n  抓取全部失败，不写盘（避免用空数据覆盖）")
        return 1

    # 以 had 盘为骨架合并四盘口
    new = {}
    for no, s in got["had"].items():
        def pick(pool):
            t = got.get(pool, {}).get(no)
            return t.get(pool, {}) if t else {}
        rec = {
            "num": no,
            "matchId": s.get("matchId"),
            "league": s.get("leagueAbbName", ""),
            "league_full": s.get("leagueAllName", ""),
            "date": s.get("matchDate", ""),
            "time": s.get("matchTime", ""),
            "week": s.get("matchWeek", ""),
            "home": s.get("homeTeamAbbName", ""),
            "away": s.get("awayTeamAbbName", ""),
            "home_full": s.get("homeTeamAllName", ""),
            "away_full": s.get("awayTeamAllName", ""),
            "home_rank": [s["homeRank"]] if s.get("homeRank") else [],
            "away_rank": [s["awayRank"]] if s.get("awayRank") else [],
            "status": s.get("matchStatus", ""),
            "sell": s.get("sellStatus"),
            "had": pick("had"),
            "hhad": pick("hhad"),
            "has_had": bool(pick("had").get("h")),
            "crs": pick("crs"),
            "ttg": pick("ttg"),
            "pools": {p: {"status": (got.get(p, {}).get(no) or {}).get("matchStatus", ""),
                          "single": (got.get(p, {}).get(no) or {}).get("bettingSingle", 0),
                          "allup": (got.get(p, {}).get(no) or {}).get("bettingAllUp", 0)}
                      for p in POOLS if got.get(p, {}).get(no)},
            "single_ok": s.get("bettingSingle") == 1,
        }
        new[no] = rec

    # 合并：已完场场次保留旧值
    merged = dict(old)
    kept = []
    for no, r in old.items():
        if no not in new:
            kept.append(no)
    merged.update(new)

    # 变动对比
    print("\n  === 赔率变动（对比上次抓取）===")
    changes = 0
    for no in sorted(new.keys(), key=lambda x: (x[:2], x)):
        o = old.get(no)
        n = new[no]
        if not o:
            print("    %s  新增场次" % no); changes += 1; continue
        ohad, nhad = o.get("had", {}), n.get("had", {})
        ohh, nhh = o.get("hhad", {}), n.get("hhad", {})
        diffs = []
        for k, cn in (("h", "主胜"), ("d", "平"), ("a", "客胜")):
            a, b = ohad.get(k), nhad.get(k)
            if a and b and a != b:
                diffs.append("%s %s→%s" % (cn, a, b))
        for k, cn in (("h", "让主"), ("d", "让平"), ("a", "让客")):
            a, b = ohh.get(k), nhh.get(k)
            if a and b and a != b:
                diffs.append("%s %s→%s" % (cn, a, b))
        ot, nt = ohad.get("updateTime"), nhad.get("updateTime")
        if diffs:
            changes += 1
            print("    %-8s %-22s %s  (更新 %s→%s)" % (
                no, n["home"] + " vs " + n["away"], "; ".join(diffs), ot or "-", nt or "-"))
        elif ot != nt:
            print("    %-8s %-22s 赔率无变化 (官方刷新 %s→%s)" % (
                no, n["home"] + " vs " + n["away"], ot or "-", nt or "-"))
    if changes == 0:
        print("    全部在售场次赔率无变动")
    if kept:
        print("\n  保留已完场场次（接口不返回）：%s" % ", ".join(sorted(kept)))

    if dry:
        print("\n  --dry 模式，未写盘")
        return 0

    json.dump(merged, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 硬性规则 25：跑完必须核对文件真的写了
    chk = json.load(open(OUT, encoding="utf-8"))
    print("\n  已写盘 %s" % OUT)
    print("  校验：文件内 %d 场（在售 %d + 已完场 %d）" % (len(chk), len(new), len(kept)))
    assert len(chk) == len(new) + len(kept), "写盘校验失败"
    print("  写盘校验通过")
    return 0

if __name__ == "__main__":
    sys.exit(main())
