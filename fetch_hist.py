# -*- coding: utf-8 -*-
"""抓取历史竞彩赛果 + 每场 4 类数据页（shuju/ouzhi/yazhi/daxiao），构建回测集
可断点续抓：已存在的 raw_hist/*.html 不重复抓。
"""
import urllib.request, ssl, re, os, json, time, datetime, random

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
os.makedirs(RAW, exist_ok=True)

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
       "Referer": "https://odds.500.com/fenxi/"}

def get(url, timeout=30, retry=3):
    last = None
    for i in range(retry):
        try:
            req = urllib.request.Request(url, headers=HDR)
            return urllib.request.urlopen(req, timeout=timeout, context=CTX).read().decode("gb18030", "ignore")
        except Exception as e:
            last = e; time.sleep(1.0 + i)
    raise last

def txt(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def parse_list(t):
    out = []
    for m in re.finditer(r'<tr id="a(\d+)"([^>]*)>(.*?)</tr>', t, re.S):
        fid, attrs, body = m.group(1), m.group(2), m.group(3)
        st = re.search(r'status="(\d+)"', attrs)
        lid = re.search(r'lid="(\d+)"', attrs)
        sid = re.search(r'sid="(\d+)"', attrs)
        no = re.search(r'周[一二三四五六日]\d{3}', body)
        lg = re.search(r'zuqiu-\d+/">([^<]+)</a>', body)
        rd = re.search(r'<td align="center">(第?\d+轮)</td>', body)
        tm = re.search(r'>(\d\d-\d\d \d\d:\d\d)<', body)
        c1 = re.search(r'class="clt1"[^>]*>(\d+)</a>', body)
        c3 = re.search(r'class="clt3"[^>]*>(\d+)</a>', body)
        reds = re.findall(r'class="red">([^<]*)</td>', body)
        half = reds[0].strip() if reds else ""
        res = reds[1].strip() if len(reds) > 1 else ""
        teams = re.findall(r'team/\d+/">([^<]+)</a>', body)
        rq = re.search(r'class="sp_sr">\(([+-]?\d+)\)</span>', body)
        rk = re.findall(r'<span class="gray">\[(\d+)\]</span>', body)
        out.append(dict(fid=fid, status=st.group(1) if st else "",
                        lid=lid.group(1) if lid else "", sid=sid.group(1) if sid else "",
                        no=no.group(0) if no else "", league=lg.group(1) if lg else "",
                        round=rd.group(1) if rd else "", kickoff=tm.group(1) if tm else "",
                        home=teams[0] if len(teams) > 0 else "", away=teams[1] if len(teams) > 1 else "",
                        home_rank=rk[0] if len(rk) > 0 else "", away_rank=rk[1] if len(rk) > 1 else "",
                        gh=int(c1.group(1)) if c1 else None, ga=int(c3.group(1)) if c3 else None,
                        half=half, result=res, jc_rq=rq.group(1) if rq else ""))
    return out

D0 = datetime.date(2026, 11, 1); D1 = datetime.date(2026, 12, 16)
KINDS = ["shuju", "ouzhi", "yazhi", "daxiao"]

matches = []
cur = D0
while cur <= D1:
    ds = cur.isoformat()
    lp = os.path.join(RAW, "list_%s.html" % ds)
    if os.path.exists(lp):
        t = open(lp, encoding="utf-8").read()
    else:
        try:
            t = get("https://live.500.com/jczq.php?e=%s" % ds)
            open(lp, "w", encoding="utf-8").write(t)
        except Exception as e:
            print("列表页失败", ds, e); cur += datetime.timedelta(days=1); continue
    for r in parse_list(t):
        if r["status"] == "4" and r["gh"] is not None and r["ga"] is not None:
            r["date"] = ds
            matches.append(r)
    cur += datetime.timedelta(days=1)
    time.sleep(0.15)

print("完场样本：%d 场" % len(matches))

need = 0; done = 0
for i, r in enumerate(matches):
    fid = r["fid"]
    for k in KINDS:
        p = os.path.join(RAW, "%s-%s.html" % (k, fid))
        if os.path.exists(p):
            done += 1; continue
        need += 1
        try:
            t = get("https://odds.500.com/fenxi/%s-%s.shtml" % (k, fid))
            open(p, "w", encoding="utf-8").write(t)
        except Exception as e:
            print("  失败 %s-%s: %s" % (k, fid, e))
        time.sleep(0.12 + random.random() * 0.10)
    if (i + 1) % 50 == 0:
        print("进度 %d/%d  新抓%d 已有%d" % (i + 1, len(matches), need, done), flush=True)

json.dump(matches, open(os.path.join(HERE, "hist_matches.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("完成。样本 %d 场，新抓 %d 页，已有 %d 页" % (len(matches), need, done))
