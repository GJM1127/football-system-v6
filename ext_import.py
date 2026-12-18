# -*- coding: utf-8 -*-
"""外部历史数据集导入器。

来源：C:\\Users\\Administrator\\Desktop\\足球历史比赛数据全集_210056场_2005-2026.md
产出：ext_hist.json（清洗后的结构化数据）

清洗规则
--------
1. 亚盘让球线必须是 0.25 的整数倍（亚洲盘标准档位），且 |线| <= 5。
   实测脏数据：-275.00 / +12.50（明显损坏）、-1.20 / -0.24 / -0.20 / +0.76 / +1.20（非标准档）。
2. 欧赔三项必须都 > 1.0（否则无法去水）。
3. 比分必须能解析成两个非负整数。
4. 保留初盘与终盘两个让球线（终盘用于验证，初盘用于走势）。

口径对齐（与 football-system 一致）
--------------------------------
  亚盘符号：负数 = 主队让球，正数 = 主队受让（与 model3.py 的 goal_line 口径相同）
  赛果：主胜 / 平 / 客胜
  结果约束：全场比分（常规时间），外部数据无加时标记，本数据集视为常规时间

不能做的事（重要）
----------------
本数据集只有「欧洲 1X2 平均赔率」，**没有竞彩官方 SP 赔率**。
因此它**不能**用于任何盈亏/ROI 计算（硬性规则第 10 条），只能用于概率与覆盖率验证。
"""
import sys, re, json, os
from collections import Counter
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
_DS_NAME = "足球历史比赛数据全集_210056场_2005-2026.md"
# 路径回退：环境变量 FOOTBALL_DATASET > 本目录 dataset/ > 本地 Windows Desktop 归档
_cands = []
if os.environ.get("FOOTBALL_DATASET"):
    _cands.append(os.environ["FOOTBALL_DATASET"])
_cands.append(os.path.join(HERE, "dataset", _DS_NAME))
_cands.append(os.path.join(HERE, _DS_NAME))
_cands.append("C:\\Users\\Administrator\\Desktop\\" + _DS_NAME)
SRC = next((c for c in _cands if os.path.isfile(c)), _cands[1])
OUT = os.path.join(HERE, "ext_hist.json")

# 联赛代码 → 中文名（对齐 football-system 的联赛口径）
LEAGUE_CN = {
    "英超(E0)": "英超", "英冠(E1)": "英冠", "英甲(E2)": "英甲", "英乙(E3)": "英乙",
    "英议联(EC)": "英议联", "西甲(SP1)": "西甲", "西乙(SP2)": "西乙",
    "意甲(I1)": "意甲", "意乙(I2)": "意乙", "德甲(D1)": "德甲", "德乙(D2)": "德乙",
    "法甲(F1)": "法甲", "法乙(F2)": "法乙", "荷甲(N1)": "荷甲", "荷乙(N2)": "荷乙",
    "葡超(P1)": "葡超", "比甲(B1)": "比甲", "土超(T1)": "土超", "希腊超(G1)": "希腊超",
    "苏超(SC0)": "苏超", "苏冠(SC1)": "苏冠", "苏甲(SC2)": "苏甲",
    "美职联(USA)": "美职联", "日本J1": "日职", "挪超(NOR)": "挪超", "瑞典超(SWE)": "瑞典超",
}

ROW = re.compile(
    r'^\|\s*(\d{4}-\d{2}-\d{2})\s*\|'      # 日期
    r'\s*([^|]*?)\s*\|'                      # 赛季
    r'\s*([^|]*?)\s*\|'                      # 联赛
    r'\s*([^|]*?)\s*\|'                      # 主队
    r'\s*([^|]*?)\s*\|'                      # 客队
    r'\s*([^|]*?)\s*\|'                      # 比分
    r'\s*([^|]*?)\s*\|'                      # 结果
    r'\s*([^|]*?)\s*\|'                      # 欧赔
    r'\s*([^|]*?)\s*\|'                      # 亚盘
    r'\s*([^|]*?)\s*\|'                      # 水位
    r'\s*([^|]*?)\s*\|?\s*$')                # 来源


def valid_line(v):
    """亚洲盘让球线必须是 0.25 的倍数且绝对值 <= 5。"""
    if v is None:
        return False
    if abs(v) > 5:
        return False
    # 0.25 的倍数：v*4 必须是整数
    return abs(v * 4 - round(v * 4)) < 1e-9


def parse_lines(s):
    """返回 (初盘, 终盘)，无则 None。"""
    s = s.strip()
    if not s or s == "—":
        return None, None
    if "→" in s:
        a, b = s.split("→")
        try:
            return float(a.strip()), float(b.strip())
        except ValueError:
            return None, None
    try:
        v = float(s)
        return v, v
    except ValueError:
        return None, None


def main():
    recs = []
    stat = Counter()
    dropped = Counter()

    with open(SRC, encoding="utf-8") as f:
        for line in f:
            if not line.startswith("|"):
                continue
            m = ROW.match(line.rstrip("\n"))
            if not m:
                continue
            stat["parsed"] += 1
            date, season, league, home, away, score, res, odds, ah, water, src = m.groups()

            # 比分
            try:
                gh, ga = [int(x) for x in score.split("-")]
                if gh < 0 or ga < 0:
                    raise ValueError
            except Exception:
                dropped["比分无法解析"] += 1
                continue

            # 欧赔
            od = None
            if odds.strip() and odds.strip() != "—":
                try:
                    od = [float(x) for x in odds.split("/")]
                    if len(od) != 3 or min(od) <= 1.0:
                        raise ValueError
                except Exception:
                    od = None
            if od is None:
                dropped["无有效欧赔"] += 1
                continue

            # 亚盘
            ah_open, ah_close = parse_lines(ah)
            if ah_open is not None and not valid_line(ah_open):
                dropped["初盘非标准让球线"] += 1
                ah_open = None
            if ah_close is not None and not valid_line(ah_close):
                dropped["终盘非标准让球线"] += 1
                ah_close = None
            if ah_open is None and ah_close is not None:
                ah_open = ah_close
            if ah_close is None and ah_open is not None:
                ah_close = ah_open

            # 赛果以比分为准，不信任文本列
            y = [1 if gh > ga else 0, 1 if gh == ga else 0, 1 if gh < ga else 0]

            recs.append(dict(
                d=date, s=season.strip(),
                lg=LEAGUE_CN.get(league.strip(), league.strip()),
                h=home.strip(), a=away.strip(),
                gh=gh, ga=ga, y=y,
                od=od,
                ao=ah_open, ac=ah_close,
                src=src.strip(),
            ))

    json.dump(recs, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)

    print("解析 %d 行，产出 %d 条有效记录" % (stat["parsed"], len(recs)))
    print("输出：%s（%.1f MB）" % (OUT, os.path.getsize(OUT) / 1048576))
    print()
    print("=== 丢弃原因 ===")
    for k, c in dropped.most_common():
        print("  %-22s %7d" % (k, c))
    print()
    n = len(recs)
    print("=== 清洗后覆盖 ===")
    print("  有欧赔        %7d  (%.1f%%)" % (n, 100.0))
    with_ah = [r for r in recs if r["ac"] is not None]
    print("  有亚盘让球线  %7d  (%.1f%%)" % (len(with_ah), 100.0 * len(with_ah) / n))
    neg = [r for r in with_ah if r["ac"] < 0]
    print("  其中负数线    %7d  (%.1f%%)  <<< 现有系统盲区" % (len(neg), 100.0 * len(neg) / max(1, len(with_ah))))
    print()
    print("=== 赛果分布 ===")
    for i, nm in enumerate(["主胜", "平", "客胜"]):
        c = sum(1 for r in recs if r["y"][i])
        print("  %-4s %7d  (%.1f%%)" % (nm, c, 100.0 * c / n))
    print()
    print("=== 联赛 Top 15（已映射中文名）===")
    for k, c in Counter(r["lg"] for r in recs).most_common(15):
        print("  %-12s %7d" % (k, c))


if __name__ == "__main__":
    main()
