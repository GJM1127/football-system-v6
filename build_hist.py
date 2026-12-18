# -*- coding: utf-8 -*-
"""从已保存的列表页重建 hist_matches.json（不联网）"""
import os, re, json, datetime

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


RAW = _raw_hist(HERE)

def parse_list(t):
    out = []
    for m in re.finditer(r'<tr id="a(\d+)"([^>]*)>(.*?)</tr>', t, re.S):
        fid, attrs, body = m.group(1), m.group(2), m.group(3)
        st = re.search(r'status="(\d+)"', attrs)
        lid = re.search(r'lid="(\d+)"', attrs)
        sid = re.search(r'sid="(\d+)"', attrs)
        no = re.search(r'周[一二三四五六日]\d{3}', body)
        lg = re.search(r'zuqiu-\d+/">([^<]+)</a>', body)
        tm = re.search(r'>(\d\d-\d\d \d\d:\d\d)<', body)
        c1 = re.search(r'class="clt1"[^>]*>(\d+)</a>', body)
        c3 = re.search(r'class="clt3"[^>]*>(\d+)</a>', body)
        reds = re.findall(r'class="red">([^<]*)</td>', body)
        teams = re.findall(r'team/\d+/">([^<]+)</a>', body)
        rq = re.search(r'class="sp_sr">\(([+-]?\d+)\)</span>', body)
        rk = re.findall(r'<span class="gray">\[(\d+)\]</span>', body)
        out.append(dict(fid=fid, status=st.group(1) if st else "",
                        lid=lid.group(1) if lid else "", sid=sid.group(1) if sid else "",
                        no=no.group(0) if no else "", league=lg.group(1) if lg else "",
                        kickoff=tm.group(1) if tm else "",
                        home=teams[0] if len(teams) > 0 else "", away=teams[1] if len(teams) > 1 else "",
                        home_rank=rk[0] if len(rk) > 0 else "", away_rank=rk[1] if len(rk) > 1 else "",
                        gh=int(c1.group(1)) if c1 else None, ga=int(c3.group(1)) if c3 else None,
                        half=reds[0].strip() if reds else "", result=reds[1].strip() if len(reds) > 1 else "",
                        jc_rq=rq.group(1) if rq else ""))
    return out

matches = []
for fn in sorted(os.listdir(RAW)):
    if not fn.startswith("list_"): continue
    ds = fn[5:-5]
    t = open(os.path.join(RAW, fn), encoding="utf-8").read()
    for r in parse_list(t):
        if r["status"] == "4" and r["gh"] is not None and r["ga"] is not None:
            r["date"] = ds
            matches.append(r)

json.dump(matches, open(os.path.join(HERE, "hist_matches.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("重建 hist_matches.json：%d 场完场" % len(matches))
