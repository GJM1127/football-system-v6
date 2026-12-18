# -*- coding: utf-8 -*-
"""玄学经验池：可复现、可回填、可统计。

固定方法（不再变动）：
  起卦 = 时间起卦 + 场次序号报数
    上卦数 = (年支 + 农历月 + 农历日 + 场次序号) mod 8，余0取8
    下卦数 = (年支 + 农历月 + 农历日 + 时支 + 场次序号) mod 8，余0取8
    动爻   = (年支 + 农历月 + 农历日 + 时支 + 场次序号) mod 6，余0取6
  体 = 主队，用 = 客队；六爻世 = 主队，应 = 客队
  时间一律取开球时刻（北京时间）

用法：
  python pool.py add            # 把本轮（model_out.json + 卦象）写入经验池
  python pool.py fill 2026-12-17   # 赛后回填指定【期号日】的比分
  python pool.py report         # 输出累计统计

日期口径（2026-12-18 统一，勿再混用）：
  date         = 竞彩【期号日/销售日】，与 intel_log.json 同口径
  kickoff_date = 【开球日】，仅供排序与参考
  两者由 jc_date.py 统一推导，不要各写各的。
"""
import os, sys, json, datetime, re, urllib.request, ssl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import jc_date
import gua

POOL = os.path.join(HERE, "gua_pool.json")
MODE = "time_seq"

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
       "Referer": "https://live.500.com/"}


def load():
    if os.path.exists(POOL):
        return json.load(open(POOL, encoding="utf-8"))
    return {"method": MODE, "created": datetime.datetime.now().isoformat(timespec="seconds"), "records": []}


def save(d):
    json.dump(d, open(POOL, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _round_year():
    """从 jczq_list.json 的销售日期键取年份（形如 '2026-12-17'）。取不到则退回当前年份。"""
    p = os.path.join(HERE, "jczq_list.json")
    try:
        ks = [k for k in json.load(open(p, encoding="utf-8")).keys() if len(k) >= 4 and k[:4].isdigit()]
        if ks:
            return int(sorted(ks)[0][:4])
    except Exception as e:
        print("  [警告] 无法从 jczq_list.json 取年份：%s" % e)
    return datetime.datetime.now().year


def rebuild():
    """按已存的起卦参数重算全部玄学字段，**保留赛后回填结果**。

    用途：gua.py 的规则修正后，池里记录的卦象/分数会过期。
    起卦参数（date/kickoff/seq/home/away）不变，故重算结果可复现。
    """
    d = load()
    n = 0
    for r in d["records"]:
        y = int(r["date"][:4])
        dt = datetime.datetime.strptime("%d-%s" % (y, r["kickoff"]), "%Y-%m-%d %H:%M")
        seq = r["seq"]
        mh = gua.meihua(dt, r["home"], r["away"], seq, MODE)
        ly = gua.liuyao(dt, mh["dong"], r["home"], r["away"], seq, MODE)
        norm, tend = gua.total(mh, ly)
        r.update(
            year_gz=mh["year_gz"], lunar=mh["lunar"], hour_zhi=mh["hour_zhi"],
            month_zhi=ly["month_zhi"], day_gz=mh["day_gz"],
            ben=mh["ben"], bian=mh["bian"], dong=mh["dong"],
            ti=mh["ti"], yong=mh["yong"], rel_ben=mh["rel_ben"], rel_bian=mh["rel_bian"],
            qigua=mh["qigua"], mh_score=mh["score"], mh_tend=mh["tend"],
            ly_name=ly["name"], ly_gong=ly["gong"], shi=ly["shi"], ying=ly["ying"],
            shi_gz=ly["shi_gz"], shi_qin=ly["shi_qin"], shi_score=ly["shi_score"],
            ying_gz=ly["ying_gz"], ying_qin=ly["ying_qin"], ying_score=ly["ying_score"],
            ly_diff=ly["diff"], ly_tend=ly["tend"],
            norm=norm, tend=tend,
            agree=(tend == r["model_dir"]),
        )
        n += 1

    # 模型字段同步：口径升级（如新增 top1_all/top3_all）后需从 model_out.json 补齐
    mo_p = os.path.join(HERE, "model_out.json")
    m = 0
    if os.path.exists(mo_p):
        mo = {(r["kickoff"][:5], r["no"]): r
              for r in json.load(open(mo_p, encoding="utf-8"))}
        for r in d["records"]:
            src = mo.get((r["kickoff"][:5], r["no"]))
            if not src:
                continue
            r["model_p"] = [src["H"], src["D"], src["A"]]
            r["model_dir"] = src["pick_name"]
            r["model_score1"] = src["dir_scores"][0][1]
            r["model_score2"] = src["dir_scores"][1][1]
            r["top1_all"] = src["top"][0][1]
            r["top3_all"] = [x[1] for x in src["top"][:3]]
            r["agree"] = (r["tend"] == r["model_dir"])
            m += 1
    save(d)
    print("重算 %d 条玄学字段，同步 %d 条模型字段（赛后回填结果保持不变）" % (n, m))
    print("合并倾向与模型一致场次：%d / %d"
          % (sum(1 for r in d["records"] if r.get("agree")), len(d["records"])))


def add():
    d = load()
    mo = json.load(open(os.path.join(HERE, "model_out.json"), encoding="utf-8"))
    have = {r["key"] for r in d["records"]}
    # 年份不能硬编码：从 jczq_list.json 的销售日期键取，否则跨年即错。
    year = _round_year()
    n = 0
    for i, r in enumerate(mo):
        key = "%s|%s" % (r["kickoff"][:5], r["no"])
        if key in have:
            continue
        dt = datetime.datetime.strptime("%d-%s" % (year, r["kickoff"]), "%Y-%m-%d %H:%M")
        seq = i + 1
        mh = gua.meihua(dt, r["home"], r["away"], seq, MODE)
        ly = gua.liuyao(dt, mh["dong"], r["home"], r["away"], seq, MODE)
        norm, tend = gua.total(mh, ly)
        d["records"].append(dict(
            key=key, date=jc_date.issue_date(r["no"], r["kickoff"], year),
            kickoff_date=jc_date.kickoff_date(r["kickoff"], year),
            no=r["no"], kickoff=r["kickoff"],
            home=r["home"], away=r["away"], league=r["league"], seq=seq,
            # 起卦参数（可复现）
            year_gz=mh["year_gz"], lunar=mh["lunar"], hour_zhi=mh["hour_zhi"],
            month_zhi=ly["month_zhi"], day_gz=mh["day_gz"],
            # 卦象
            ben=mh["ben"], bian=mh["bian"], dong=mh["dong"],
            ti=mh["ti"], yong=mh["yong"], rel_ben=mh["rel_ben"], rel_bian=mh["rel_bian"],
            qigua=mh["qigua"], mh_score=mh["score"], mh_tend=mh["tend"],
            ly_name=ly["name"], ly_gong=ly["gong"], shi=ly["shi"], ying=ly["ying"],
            shi_gz=ly["shi_gz"], shi_qin=ly["shi_qin"], shi_score=ly["shi_score"],
            ying_gz=ly["ying_gz"], ying_qin=ly["ying_qin"], ying_score=ly["ying_score"],
            ly_diff=ly["diff"], ly_tend=ly["tend"],
            norm=norm, tend=tend,
            # 模型
            model_p=[r["H"], r["D"], r["A"]], model_dir=r["pick_name"],
            # 比分两套口径，不可混用：
            #   dir_scores = 按预测方向过滤后的比分（供"方向内首选/次选"用）
            #   top        = 全部比分按概率排序（供与 backtest.py 的 top1/top3 基准对比）
            model_score1=r["dir_scores"][0][1], model_score2=r["dir_scores"][1][1],
            top1_all=r["top"][0][1], top3_all=[x[1] for x in r["top"][:3]],
            agree=(tend == r["pick_name"]),
            # 赛后回填
            gh=None, ga=None, result=None,
            gua_hit=None, model_hit=None, score1_hit=None, score2_hit=None,
            top1_hit=None, top3_hit=None))
        n += 1
    save(d)
    print("新增 %d 条，经验池共 %d 条" % (n, len(d["records"])))


def get(url, timeout=25):
    req = urllib.request.Request(url, headers=HDR)
    return urllib.request.urlopen(req, timeout=timeout, context=CTX).read().decode("gb18030", "ignore")


def fill(date):
    """回填：按【期号日】抓 500.com 竞彩列表页，用 编号+主客队 匹配。

    注意：500.com 列表页的 e 参数是期号日（销售日），周四场次在 12-17 页。
    本函数与 intel.py log_fill() 一样按 date 精确匹配，但 date 现在统一为期号日，
    所以传参与 fill_results.py 的列表页日期一致。
    """
    d = load()
    try:
        t = get("https://live.500.com/jczq.php?e=%s" % date)
    except Exception as e:
        print("列表页失败：", e); return
    rows = []
    for m in re.finditer(r'<tr id="a(\d+)"([^>]*)>(.*?)</tr>', t, re.S):
        body = m.group(3)
        no = re.search(r'周[一二三四五六日]\d{3}', body)
        c1 = re.search(r'class="clt1"[^>]*>(\d+)</a>', body)
        c3 = re.search(r'class="clt3"[^>]*>(\d+)</a>', body)
        teams = re.findall(r'team/\d+/">([^<]+)</a>', body)
        st = re.search(r'status="(\d+)"', m.group(2))
        if no and c1 and c3 and len(teams) >= 2:
            rows.append(dict(no=no.group(0), home=teams[0], away=teams[1],
                             gh=int(c1.group(1)), ga=int(c3.group(1)),
                             status=st.group(1) if st else ""))
    n = 0
    for r in d["records"]:
        if r["date"] != date or r["gh"] is not None:
            continue
        for x in rows:
            if x["no"] == r["no"] and x["home"] == r["home"] and x["away"] == r["away"]:
                r["gh"], r["ga"] = x["gh"], x["ga"]
                r["result"] = "主胜" if x["gh"] > x["ga"] else ("平" if x["gh"] == x["ga"] else "客胜")
                r["gua_hit"] = (r["tend"] == r["result"])
                r["model_hit"] = (r["model_dir"] == r["result"])
                sc = "%d-%d" % (x["gh"], x["ga"])
                r["score1_hit"] = (r["model_score1"] == sc)
                r["score2_hit"] = (r["model_score1"] == sc or r["model_score2"] == sc)
                n += 1
                break
    save(d)
    print("回填 %d 场（%s）" % (n, date))


def report():
    d = load()
    recs = d["records"]
    done = [r for r in recs if r["gh"] is not None]
    print("经验池：共 %d 条，已回填 %d 条\n" % (len(recs), len(done)))
    if not done:
        print("尚无已完场记录，无法统计。")
        return
    print("%-30s %8s %8s" % ("项目", "命中", "命中率"))
    print("-" * 52)
    # 比分口径警告：score1_hit / score2_hit 是【方向内】口径（只在模型所选方向里取比分），
    # 与 daily_compare.py 的「首选比分」(top1_hit，全场最高) 不是同一个东西。
    # 同名不同义极易误读，这里把口径写进标签。
    for lab, key in [("玄学层方向", "gua_hit"), ("模型方向", "model_hit"),
                     ("比分·方向内首选", "score1_hit"),
                     ("比分·方向内首选或次选", "score2_hit"),
                     ("比分·全场首选(同回测口径)", "top1_hit"),
                     ("比分·全场前三(同回测口径)", "top3_hit")]:
        if key not in done[0]:
            continue
        h = sum(1 for r in done if r[key])
        print("%-30s %4d/%-4d %7.2f%%" % (lab, h, len(done), 100.0 * h / len(done)))
    print()
    print("  口径说明：「方向内」= 只在模型所选方向里取比分；「全场」= 全部比分里取最高，")
    print("            后者才能与 547 场回测基准（首选 10.60% / 前三 28.88%）直接对比。")
    print()
    ag = [r for r in done if r["agree"]]; dg = [r for r in done if not r["agree"]]
    for lab, sub in [("玄学与模型一致", ag), ("玄学与模型分歧", dg)]:
        if not sub: continue
        mh = sum(1 for r in sub if r["model_hit"])
        gh = sum(1 for r in sub if r["gua_hit"])
        print("%-14s %3d 场 | 模型命中 %.1f%% | 玄学命中 %.1f%%" % (
            lab, len(sub), 100.0 * mh / len(sub), 100.0 * gh / len(sub)))
    print()
    print("判读标准：")
    print("  · 玄学层命中率若长期显著低于模型，说明它没有增量价值，应停用。")
    print("  · 「一致」组模型命中率若显著高于「分歧」组，说明玄学可作筛选器。")
    print("  · 两者若都无差异（样本需 ≥100 场），说明玄学层无效。")
    print("  · 当前样本 %d 场，统计结论尚不可靠。" % len(done))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "add":
        add()
    elif cmd == "fill":
        for dt in sys.argv[2:]:
            fill(dt)
    elif cmd == "rebuild":
        rebuild()
    else:
        report()
