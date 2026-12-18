# -*- coding: utf-8 -*-
"""把 raw/ 下的 500.com 数据页解析成结构化 JSON：match_data.json"""
import re, json, os, html as htmlmod

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")


def text(s):
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmlmod.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def read(kind, fid):
    p = os.path.join(RAW, f"{kind}-{fid}.html")
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""


def num(s):
    m = re.search(r"-?\d+(?:\.\d+)?", s.replace(",", ""))
    return float(m.group()) if m else None


# ---------- 积分排名 ----------
def parse_standings(h, title):
    i = h.find(title)
    if i < 0:
        return {}
    seg = h[i:i + 9000]
    names = [text(x) for x in re.findall(r'<div class="team_name">(.*?)</div>', seg, re.S)][:2]
    tables = []
    for tb in re.findall(r'<table[^>]*class="pub_table"[^>]*>(.*?)</table>', seg, re.S):
        rows = {}
        for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
            tds = [text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S)]
            if len(tds) >= 11 and tds[0] in ("总成绩", "主场", "客场"):
                rows[tds[0]] = dict(zip(["label", "played", "win", "draw", "lose", "gf", "ga", "gd", "pts", "rank", "winrate"], tds))
        if rows:
            tables.append(rows)
    if not tables:
        return {}
    out = {}
    for idx, key in enumerate(["home", "away"]):
        if idx < len(tables):
            out[key] = {"name": names[idx] if idx < len(names) else "", "rows": tables[idx]}
    return out


# ---------- 交战史 ----------
def parse_h2h(h):
    i = h.find('id="team_jiaozhan"')
    if i < 0:
        return {}
    seg = h[i:i + 12000]
    summary = ""
    m = re.search(r'<span class="his_info">(.*?)</div>', seg, re.S)
    if m:
        summary = text(m.group(1))
    games = []
    tb = re.search(r'<table[^>]*class="pub_table"[^>]*>(.*?)</table>', seg, re.S)
    if tb:
        for r in re.finditer(r"<tr[^>]*>(.*?)</tr>", tb.group(1), re.S):
            tds = re.findall(r"<td[^>]*>(.*?)</td>", r.group(1), re.S)
            if len(tds) < 6:
                continue
            date = text(tds[1])
            if not re.match(r"\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{2}", date):
                continue
            dz = tds[2]
            hm = re.search(r'<span class="dz-l[^"]*">(.*?)</span>', dz, re.S)
            am = re.search(r'<span class="dz-r[^"]*">(.*?)</span>', dz, re.S)
            em = re.search(r"<em>(.*?)</em>", dz, re.S)
            games.append({"comp": text(tds[0]), "date": date,
                          "home": text(hm.group(1)) if hm else "", "away": text(am.group(1)) if am else "",
                          "score": text(em.group(1)) if em else "", "result": text(tds[5]) if len(tds) > 5 else ""})
    return {"summary": summary, "games": games}


# ---------- 近期战绩 ----------
def parse_form(h):
    i = h.find('id="shuju-record"')
    if i < 0:
        return {}
    seg = h[i:i + 60000]
    parts = re.split(r'(?=<strong class="team_name">)', seg)
    out = {}
    for part in parts[1:]:
        name = text(part[:300].split("</strong>")[0])
        tb = re.search(r'<table[^>]*class="pub_table"[^>]*>(.*?)</table>', part, re.S)
        if not tb or not name:
            continue
        games = []
        for r in re.finditer(r"<tr[^>]*>(.*?)</tr>", tb.group(1), re.S):
            tds = re.findall(r"<td[^>]*>(.*?)</td>", r.group(1), re.S)
            if len(tds) < 6:
                continue
            comp, date = text(tds[0]), text(tds[1])
            if not re.match(r"\d{2}-\d{2}-\d{2}", date):
                continue
            dz = tds[2]
            hm = re.search(r'<span class="dz-l[^"]*">(.*?)</span>', dz, re.S)
            am = re.search(r'<span class="dz-r[^"]*">(.*?)</span>', dz, re.S)
            em = re.search(r"<em>(.*?)</em>", dz, re.S)
            score = text(em.group(1)) if em else ""
            gm = re.match(r"(\d+)\s*-\s*(\d+)", score)
            res = text(tds[5])
            if not gm or res not in ("胜", "平", "负"):
                continue
            gh, ga = int(gm.group(1)), int(gm.group(2))
            tracked_home = "dz-l zhu" in dz
            games.append({"comp": comp, "date": date,
                          "home": text(hm.group(1)) if hm else "", "away": text(am.group(1)) if am else "",
                          "gh": gh, "ga": ga, "score": f"{gh}-{ga}",
                          "tracked_home": tracked_home,
                          "gf": gh if tracked_home else ga, "ga_": ga if tracked_home else gh,
                          "result": res, "handicap": text(tds[3]), "half": text(tds[4]),
                          "ou": text(tds[7]) if len(tds) > 7 else ""})
        if games:
            out[name] = games
    return out


# ---------- 未来赛程 ----------
def parse_fixtures(h):
    i = h.find('id="shuju-fixtures"')
    if i < 0:
        return {}
    seg = h[i:i + 30000]
    names = [re.sub(r"\[.*?\]", "", text(x)).strip()
             for x in re.findall(r'class="team_name">(.*?)</div>', seg, re.S)][:2]
    tables = re.findall(r'<table[^>]*class="pub_table"[^>]*>(.*?)</table>', seg, re.S)
    out = {}
    for idx, tb in enumerate(tables[:2]):
        name = names[idx] if idx < len(names) else f"team{idx}"
        games = []
        for r in re.finditer(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
            tds = re.findall(r"<td[^>]*>(.*?)</td>", r.group(1), re.S)
            if len(tds) < 3:
                continue
            date = text(tds[1])
            if not re.match(r"\d{4}-\d{2}-\d{2}", date):
                continue
            dz = tds[2]
            hm = re.search(r'class="dz-l[^"]*"[^>]*>(.*?)</a>', dz, re.S) or re.search(r'class="dz-l[^"]*"[^>]*>(.*?)</span>', dz, re.S)
            am = re.search(r'class="dz-r[^"]*"[^>]*>(.*?)</a>', dz, re.S) or re.search(r'class="dz-r[^"]*"[^>]*>(.*?)</span>', dz, re.S)
            games.append({"comp": text(tds[0]), "date": date,
                          "home": text(hm.group(1)) if hm else "", "away": text(am.group(1)) if am else "",
                          "gap": text(tds[3]) if len(tds) > 3 else ""})
        if games:
            out[name] = games
    return out


def parse_block_text(h, anchor, limit=2500):
    i = h.find(anchor)
    if i < 0:
        return ""
    seg = h[i:i + limit]
    seg = re.sub(r"<script.*?</script>", " ", seg, flags=re.S)
    return text(seg)


# ---------- 欧赔 / 让球 ----------
def parse_odds_table(h, with_handicap=False):
    chunks = re.split(r'(?=<tr class="tr[12]" id="\d+")', h)
    out = []
    for ch in chunks[1:]:
        cid = re.match(r'<tr class="tr[12]" id="(\d+)"', ch)
        if not cid:
            continue
        comp = re.search(r'class="tb_plgs"[^>]*title="([^"]*)"', ch) or re.search(r'title="([^"]*)"[^>]*class="tb_plgs"', ch)
        if not comp:
            comp = re.search(r'<span class="quancheng"[^>]*>(.*?)</span>', ch, re.S)
        company = text(comp.group(1)) if comp else ""
        nested = re.findall(r'<table[^>]*class="pl_table_data"[^>]*>(.*?)</table>', ch, re.S)
        if not nested:
            continue
        def two_rows(tb):
            rs = []
            for r in re.finditer(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
                tds = [text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", r.group(1), re.S)]
                tds = [t for t in tds if t != ""]
                if tds:
                    rs.append(tds)
            return rs[:2]
        odds = two_rows(nested[0])
        probs = two_rows(nested[1]) if len(nested) > 1 else []
        rets = two_rows(nested[2]) if len(nested) > 2 else []
        kelly = two_rows(nested[3]) if len(nested) > 3 else []
        rec = {"cid": cid.group(1), "company": company,
               "open": odds[0] if len(odds) > 0 else [], "live": odds[1] if len(odds) > 1 else [],
               "prob_open": probs[0] if len(probs) > 0 else [], "prob_live": probs[1] if len(probs) > 1 else [],
               "return_open": rets[0] if len(rets) > 0 else [], "return_live": rets[1] if len(rets) > 1 else [],
               "kelly_open": kelly[0] if len(kelly) > 0 else [], "kelly_live": kelly[1] if len(kelly) > 1 else []}
        if with_handicap:
            hd = re.search(r'<td[^>]*>\s*([+-]?\d+)\s*</td>', ch.split('pl_table_data')[0])
            rec["handicap"] = hd.group(1) if hd else ""
        out.append(rec)
    return out


# ---------- 亚盘 / 大小球 ----------
def parse_line_table(h):
    chunks = re.split(r'(?=<tr class="tr[12]" xls="row" id="\d+")', h)
    out = []
    for ch in chunks[1:]:
        cid = re.match(r'<tr class="tr[12]" xls="row" id="(\d+)"', ch)
        if not cid:
            continue
        comp = re.search(r'class="tb_plgs"[^>]*title="([^"]*)"', ch) or re.search(r'title="([^"]*)"[^>]*class="tb_plgs"', ch)
        if not comp:
            m_td = re.search(r'<td[^>]*class="tb_plgs"[^>]*>(.*?)</td>', ch, re.S)
            if m_td:
                comp = re.search(r'title="([^"]*)"', m_td.group(1)) or re.search(r'<span class="quancheng"[^>]*>(.*?)</span>', m_td.group(1), re.S)
        company = text(comp.group(1)) if comp else ""
        nested = re.findall(r'<table[^>]*class="pl_table_data"[^>]*>(.*?)</table>', ch, re.S)
        if len(nested) < 2:
            continue
        def one(tb):
            r = re.search(r"<tr[^>]*>(.*?)</tr>", tb, re.S)
            if not r:
                return {}
            tds = re.findall(r"<td[^>]*>(.*?)</td>", r.group(1), re.S)
            vals = [text(x) for x in tds]
            ref = ""
            for t in tds:
                mm = re.search(r'ref="([^"]*)"', t)
                if mm:
                    ref = mm.group(1)
            line = vals[1] if len(vals) > 1 else ""
            return {"up": vals[0] if vals else "", "line": line, "down": vals[2] if len(vals) > 2 else "", "ref": ref}
        times = re.findall(r"<time>([^<]*)</time>", ch)
        out.append({"cid": cid.group(1), "company": company,
                    "live": one(nested[0]), "live_time": times[0] if times else "",
                    "open": one(nested[1]), "open_time": times[1] if len(times) > 1 else ""})
    return out


# ---------- 比分指数 ----------
def parse_bifen(h):
    out = []
    parts = re.split(r'<td rowspan="\d+" class="tb_plgs">', h)
    for part in parts[1:]:
        company = text(part[:120].split("</td>")[0])
        labels = [text(x) for x in re.findall(r'class="bifen-current-label[^"]*">(.*?)</td>', part, re.S)]
        values = [text(x) for x in re.findall(r'class="bifen-current-value[^"]*">(.*?)</span>', part, re.S)]
        if labels and values and len(labels) == len(values):
            out.append({"company": company, "odds": dict(zip(labels, values))})
    return out


def main():
    data = json.load(open(os.path.join(HERE, "jczq_list.json"), encoding="utf-8"))
    seen, matches = set(), []
    for day, rows in data.items():
        for r in rows:
            if r["fid"] not in seen:
                seen.add(r["fid"]); matches.append(r)
    result = {}
    for m in matches:
        fid = m["fid"]
        h = read("shuju", fid)
        rec = dict(m)
        rec["standings_league"] = parse_standings(h, "赛前联赛积分排名")
        rec["standings_cup"] = parse_standings(h, "赛前杯赛排名")
        rec["h2h"] = parse_h2h(h)
        rec["form"] = parse_form(h)
        rec["fixtures"] = parse_fixtures(h)
        rec["averages"] = parse_block_text(h, 'id="shuju-averages"', 3000)
        rec["lineup"] = parse_block_text(h, 'id="shuju-lineup"', 3000)
        rec["recommend"] = parse_block_text(h, 'id="shuju-recommend"', 2000)
        rec["ouzhi"] = parse_odds_table(read("ouzhi", fid))
        rec["rangqiu"] = parse_odds_table(read("rangqiu", fid), with_handicap=True)
        rec["yazhi"] = parse_line_table(read("yazhi", fid))
        rec["daxiao"] = parse_line_table(read("daxiao", fid))
        rec["bifen"] = parse_bifen(read("bifen", fid))
        result[fid] = rec
        print(f"解析完成 {m['no']} {m['home']} vs {m['away']} | 欧赔公司 {len(rec['ouzhi'])} | 亚盘 {len(rec['yazhi'])} | 大小 {len(rec['daxiao'])} | 比分 {len(rec['bifen'])} | 近期 主{len(list(rec['form'].values())[0]) if rec['form'] else 0}/客{len(list(rec['form'].values())[1]) if len(rec['form'])>1 else 0}")
    with open(os.path.join(HERE, "match_data.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print("已保存 match_data.json")


if __name__ == "__main__":
    main()
