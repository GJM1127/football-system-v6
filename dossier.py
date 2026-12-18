# -*- coding: utf-8 -*-
"""生成每场比赛的档案摘要（供人工/模型判断）"""
import json, re, os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))


def to_date(s):
    for fmt in ("%y-%m-%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except Exception:
            pass
    return None


def devig(odds):
    """返回去水后的概率（按比例法）"""
    try:
        o = [float(x) for x in odds]
    except Exception:
        return None
    if any(x <= 1.0 for x in o):
        return None
    inv = [1 / x for x in o]
    s = sum(inv)
    return [i / s for i in inv]


def team_key(form, short):
    """把竞彩简称对应到数据页里的全称；数据页主队在前、客队在后"""
    if short in form:
        return short
    for k in form:
        if k.startswith(short) or short.startswith(k) or short in k:
            return k
    return None


def form_summary(games, n=6):
    out = []
    for g in games[:n]:
        out.append(f'{g["date"][5:]} {g["comp"]} {"主" if g["tracked_home"] else "客"} {g["gf"]}-{g["ga_"]} {g["result"]}')
    return " | ".join(out)


def stats(games, n=10, only_home=None):
    gs = games[:n]
    if only_home is not None:
        gs = [g for g in gs if g["tracked_home"] == only_home]
    if not gs:
        return None
    w = sum(1 for g in gs if g["result"] == "胜")
    d = sum(1 for g in gs if g["result"] == "平")
    l = sum(1 for g in gs if g["result"] == "负")
    gf = sum(g["gf"] for g in gs)
    ga = sum(g["ga_"] for g in gs)
    return {"n": len(gs), "w": w, "d": d, "l": l, "gf": gf, "ga": ga, "gf_avg": gf / len(gs), "ga_avg": ga / len(gs)}


def main():
    data = json.load(open(os.path.join(HERE, "match_data.json"), encoding="utf-8"))
    uecl = {x["team"]: x for x in json.load(open(os.path.join(HERE, "uecl_table.json"), encoding="utf-8"))}
    lines = []
    for fid, m in data.items():
        L = []
        L.append("=" * 100)
        L.append(f'{m["no"]}  {m["league"]} {m["round"]}  开球(北京) {m["kickoff_bj"]}  fid {fid}')
        L.append(f'  {m["home"]}[{m["home_rank"]}] vs {m["away"]}[{m["away_rank"]}]   竞彩让球 {m["jc_rq"]}  亚盘 {m["asian"]}')
        # 欧协联积分形势
        if m["league"] == "欧协联":
            for side, short in (("home", m["home"]), ("away", m["away"])):
                st = m["standings_league"].get(side, {}).get("rows", {}).get("总成绩")
                if st:
                    L.append(f'  [{side}] 欧协联 {st["played"]}赛 {st["win"]}胜{st["draw"]}平{st["lose"]}负 进{st["gf"]}失{st["ga"]} {st["pts"]}分 排名{st["rank"]}'
                             f' | 主场 {m["standings_league"][side]["rows"]["主场"]["win"]}胜{m["standings_league"][side]["rows"]["主场"]["draw"]}平{m["standings_league"][side]["rows"]["主场"]["lose"]}负'
                             f' | 客场 {m["standings_league"][side]["rows"]["客场"]["win"]}胜{m["standings_league"][side]["rows"]["客场"]["draw"]}平{m["standings_league"][side]["rows"]["客场"]["lose"]}负')
        else:
            for side in ("home", "away"):
                st = m["standings_league"].get(side, {}).get("rows", {})
                if st:
                    t = st.get("总成绩", {})
                    h = st.get("主场", {}); a = st.get("客场", {})
                    L.append(f'  [{side}] 联赛 {t.get("played")}赛 {t.get("win")}胜{t.get("draw")}平{t.get("lose")}负 进{t.get("gf")}失{t.get("ga")} {t.get("pts")}分 排名{t.get("rank")}'
                             f' | 主场 {h.get("win")}胜{h.get("draw")}平{h.get("lose")}负 | 客场 {a.get("win")}胜{a.get("draw")}平{a.get("lose")}负')
                else:
                    L.append(f'  [{side}] 无联赛排名数据（本场为杯赛/决赛）')
        # 近期战绩（数据页主队在前、客队在后）
        fk = list(m["form"].keys())
        pair = [(m["home"], fk[0] if len(fk) > 0 else None), (m["away"], fk[1] if len(fk) > 1 else None)]
        for short, k in pair:
            if not k:
                L.append(f'  近期[{short}]: 无数据')
                continue
            gs = m["form"][k]
            s10 = stats(gs, 10)
            L.append(f'  近期[{k}] 近10场 {s10["w"]}胜{s10["d"]}平{s10["l"]}负 进{s10["gf"]}失{s10["ga"]} (均进{s10["gf_avg"]:.2f} 均失{s10["ga_avg"]:.2f})')
            L.append(f'     近6场: {form_summary(gs, 6)}')
            last = gs[0]
            L.append(f'     上一场: {last["date"]} {last["comp"]} {"主" if last["tracked_home"] else "客"} {last["home"]} {last["score"]} {last["away"]}')
        # 未来赛程
        xk = list(m["fixtures"].keys())
        for short, k in [(m["home"], xk[0] if len(xk) > 0 else None), (m["away"], xk[1] if len(xk) > 1 else None)]:
            if k and m["fixtures"][k]:
                f0 = m["fixtures"][k][0]
                L.append(f'  下场[{k}]: {f0["date"]} {f0["comp"]} {f0["home"]} vs {f0["away"]} (间隔{f0["gap"]})')
        # 交锋
        h2h = m["h2h"].get("summary", "")
        if h2h:
            L.append(f'  交锋: {h2h}')
        # 欧赔：竞彩官方 + 主流
        L.append('  欧赔(初->即时):')
        for r in m["ouzhi"]:
            if r["company"] in ("官*", "威***", "*门", "立*", "B*****", "*冠", "P*********", "易**"):
                o, lv = r["open"], r["live"]
                if len(o) >= 3 and len(lv) >= 3:
                    pv = devig(lv[:3])
                    ps = " ".join(f"{p*100:.1f}%" for p in pv) if pv else ""
                    L.append(f'     {r["company"]:<12} {o[0]:>5} {o[1]:>5} {o[2]:>5}  ->  {lv[0]:>5} {lv[1]:>5} {lv[2]:>5}   即时概率 {ps}  凯利 {" ".join(r["kelly_live"][:3]) if r["kelly_live"] else "-"}')
        # 亚盘
        L.append('  亚盘(即时 | 初盘):')
        for r in m["yazhi"][:8]:
            lv, op = r["live"], r["open"]
            if lv.get("line") and op.get("line"):
                L.append(f'     {r["company"]:<12} {lv["up"]:>8} {lv["line"]:<10} {lv["down"]:>8} ({r["live_time"]})  |  {op["up"]:>6} {op["line"]:<10} {op["down"]:>6} ({r["open_time"]})')
        # 大小球
        L.append('  大小球(即时 | 初盘):')
        for r in m["daxiao"][:6]:
            lv, op = r["live"], r["open"]
            if lv.get("line") and op.get("line"):
                L.append(f'     {r["company"]:<12} {lv["up"]:>8} {lv["line"]:<8} {lv["down"]:>8} ({r["live_time"]})  |  {op["up"]:>6} {op["line"]:<8} {op["down"]:>6} ({r["open_time"]})')
        # 竞彩比分赔率
        if m["bifen"]:
            od = m["bifen"][0]["odds"]
            items = []
            for k, v in od.items():
                try:
                    items.append((k, float(v)))
                except Exception:
                    pass
            items.sort(key=lambda x: x[1])
            L.append('  竞彩比分赔率(最低8项): ' + "  ".join(f"{k}:{v}" for k, v in items[:8]))
            tot = sum(1 / v for _, v in items)
            L.append(f'     比分赔率隐含总概率(去水前) {tot*100:.1f}%')
        # 预计阵容是否可用
        lu = m.get("lineup", "")
        L.append(f'  预计阵容: {"有" if "首发" in lu else "无"}  (长度 {len(lu)})')
        lines.append("\n".join(L))
    out = "\n\n".join(lines)
    with open(os.path.join(HERE, "dossier.txt"), "w", encoding="utf-8") as f:
        f.write(out)
    print(out)


if __name__ == "__main__":
    main()
