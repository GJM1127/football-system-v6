# -*- coding: utf-8 -*-
"""
三方对照闸门：亚盘 × 欧赔 × 基本面，出方案【之前】必须跑
用法：
  python system/tri_check.py 2026-11-21 --batch 周六
  python system/tri_check.py 2026-11-21 --batch 周六 --parlay   # 附 2串1 组合建议

设计动因（2026-11-21 老板追问）：
  此前只做"分别看盘口、分别看欧赔、文字判断同向"，没有量化对照、没有可复核表。
  结果 004 布里斯班：亚盘主水降、欧赔主胜概率升（双指主队），却推了客胜 —— 违反 R-S1，
  0:0 输掉。若这张表在出方案前跑过，该场会被直接拦掉。
  → 从本批起：三方不一致的场次，一律不进入选腿池。

口径（R-S13：线为主、水位为辅）：2026-12-05 修正（12-04 010 教训，全量 146,882 场验证）
  亚盘方向：让球数增加（主队让得更多）= 看好主队(+1)；减少 = 看淡主队(-1)。
            **线不变时 ah_dir 一律记 0**——水位不再当方向投票（旧口径「主水升=看淡主队」
            已被证伪：主水大升组主胜率 37.7% 仍是三项最高，客胜仅 34.2%，方向没反转）。
            主水升 ≥+0.10 只作【概率修正器】：同欧赔概率桶内主胜率实测低 4~7pp（7 桶 6 桶同号），
            按 R-S23 对「买主胜」的腿下调 6pp 后再算 EV。
            主水降 ≤-0.10 各桶差值 +2.6/-2.5/+4.7/+4.1/+8.9/-1.6/-2.4 方向混乱＝噪声，禁止使用。
  欧赔方向：去水后主胜概率变动 ≥2pp 才算有方向。
  基本面向：fund_YYYYMMDD.json 里的 bias 字段（主/客/中），由人工判定并留档。

进池规则（2026-11-26 二次修正，老板批准，R-S15 完整实现 + 盘赔共识优先）：
  ★★三方一致       → 进池
  ★两项一致         → 观察区（2026-12-05 H15 撤线：连续 5 腿亏损，不进主推、不入串关）
  △盘赔主导         → 进池（亚盘+欧赔同向、bias 反向；主观 bias 不否决市场共识，降级置信）
  弱/静止→回落      → 进池（盘赔双静止，方向回落 p 最大者，照常过 EV 校验）
  ⚠盘赔背离        → 不进池（亚盘与欧赔本身反向，市场自己没共识）
  缺 bias          → 不进池
  ★ 进池硬闸只剩 R-S16 gap≤+10%（异常盘）。EV / R-S14 p<20% 均降级为标注
    （2026-12-18：EV 上限=返奖率 0.8879，结构上不可能 ≥1，旧门槛拦掉 100% 腿）
    硬门槛——本次是修「规则实现欠账」，不是降门槛放水。

  立规动因（11-26）：连续 4 业务日 0 推荐，同期弃错率 55.4%；当日 005 塞尔塔主胜
  EV1.04、011 弗赖堡客胜 EV1.03 被「背离/静止」误杀，最优两腿联合本可达 1.07。
  历史 15 日理论最优两腿联合 EV 中位数 0.8103、8/15 天≥0.80，证明门槛可达，
  问题在选腿池被闸门砍窄，不在门槛。
"""
import sys, os, json, datetime, itertools

sys.stdout.reconfigure(encoding='utf-8')
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYS = os.path.dirname(os.path.abspath(__file__))

WATER_EPS = 0.02     # 主水变动 <0.02 视为不动
# 2026-12-13 上调 1.0 → 2.0：48,495 场七季分档验证（system/eu_move_bands.py）
#   1.0–1.5pp 超额 −0.7pp（z=−1.19，7 季 6 负，反着买也 −0.1pp = 纯抽水）
#   1.5–2.0pp 超额 −0.4pp（z=−0.55）
#   2.0–3.0pp 超额 +0.4pp / 3.0–5.0pp 超额 +1.2pp（z=2.18，唯一显著）
#   立规动因：12-13 周日005 拉齐奥，精确位移 −1.02pp 刚好过 1.0 线，判客胜，结果 2:1 主胜。
#   抬到 2.0pp 后全样本超额 +0.3→+0.8pp，保留 43.5% 场次（不算少）。
PROB_EPS = 2.0       # 欧赔主胜概率变动 <2pp 视为不动（噪声区）
WATER_PEN_PP = 6.0   # R-S23：线不变且主水升 ≥+0.10 时，买主胜腿的 p 下调 6pp（12-04 全量验证）

# 2串1 联合 EV 三档（严格照 R-S6，不采用「降到 0.771」的方案）
#   2026-11-22 曾拟把门槛下调到 0.771（2串1 返奖率基线），自查后否决：
#   ① 违反 H12 明文禁令「0.80 是结构结论，n=1 严禁据此调门槛，需 ≥30 单独立样本」
#   ② 实测 official 11 个有 ≥2 腿的交易日里，8 天联合 EV ≥0.80、中位数 0.8924
#      → 0.80 是可达的，不存在「结构上不可能达标」。单腿 EV>1 时组合自然过线。
#   → 门槛维持 R-S6 原文：≥0.80 出手 / 0.78–0.80 单腿或降注 / <0.78 弃场
# ── EV 定位（2026-12-18 定，对齐知识库 R-S8 v5.1 修订）
#
# 知识库 R-S8（v5.1 修订）原文：
#   「EV<1.00 不再否决（竞彩精算负期望是结构性的）；只作文本列示，
#     避免把「负EV」误读成「方向有问题」」
# 知识库 v5.1 总纲：
#   「竞彩负 EV 是精算结构，不作否决…… EV 仅列示」
#
# 实测依据（1,875 场 / 5,169 条腿，system/external/engine_*.csv）：
#   · 竞彩抽水 12.62%，返奖率 88.79%
#   · EV 理论上限（概率完美时）= 返奖率 = 0.8879 → 结构上不可能 ≥1.00
#   · 实测 EV mean 0.8715 / median 0.8854 / max 0.9884 / **≥1 的腿 0 条**
#   · 若 EV_FLOOR=1.00 作硬拦 → 拦掉 100% 腿，系统必然全批空仓
#
# 因此 EV **不作否决开关**，降级为参考列。方向判断主轴 = 盘口行为信号
# （R-A1 / R-A5 / 欧赔位移 ≥2.0pp）+ 概率分档。
#
# 保留的真硬闸只有 R-S16 gap>+10%（竞彩明显高于欧赔公平价 = 异常盘）。
#
# 对比实测（同批数据两种排序的 ROI）：
#   按 EV 排 → 最高档 ROI −18.6%
#   按 mf 排 → 最高档 ROI −11.3%   （少亏 7 个点）
# 原因：EV 高的腿往往是赔率虚高，抽水绝对值更大。
EV_FLOOR = 0.0           # v5.1 口径：EV 只列示不否决（0.0 = 不设下限）
EV_WARN = 0.80           # 低于此值仅打标注，不否决
PARLAY_FLOOR = 0.80      # 旧 R-S6 开口文案残留，2026-12-16 已停用
PARLAY_REDUCE = 0.78     # 同上


def load(date):
    ymd = date.replace('-', '')
    jc = json.load(open(os.path.join(BASE, 'jc_%s.json' % ymd), encoding='utf-8'))
    oj = {}
    p = os.path.join(BASE, 'odds_500_%s.json' % ymd)
    if os.path.exists(p):
        oj = json.load(open(p, encoding='utf-8'))
    fp = os.path.join(SYS, 'fund_%s.json' % ymd)
    fd = json.load(open(fp, encoding='utf-8')) if os.path.exists(fp) else {}
    return jc, oj, fd


def devig(prices):
    # 2026-12-16 升级：简单归一化 → power method
    #   44,299 场 Pinnacle 收盘校准对比（system/devig_compare.py）：
    #   简单归一化在 0.6–0.8 桶偏差 +2.6 ~ +3.1pp（系统性低估热门）；
    #   power method 同桶 +1.1 ~ +1.8pp，全桶偏差约为前者一半。
    #   逻辑：求 k 使 sum((1/odds)^k)=1，冷门概率被下调、热门被上调。
    inv = [1.0 / x for x in prices]
    s = sum(inv)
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
    return [x / ss for x in ps], s


def tri(date, batch='', show_parlay=False, ignore_kickoff=False):
    jc, oj, fd = load(date)
    ex = fd.get('_excluded', {})
    ms = [m for m in jc if m['num'].startswith(batch)] if batch else jc
    rows, pool = [], []
    near, anycand = [], []      # v4.1 必出 2串1 强制补腿用（方向接近 / 当日 EV 最高）
    judged = []                 # v4.2 judge 快照（dircheck 唯一口径源）

    # 竞彩 SP 取数优先级：jc_YYYYMMDD.json 的 nspf（无让球，最新一次抓取）
    #   > odds_500_YYYYMMDD.json 的 eu.jc_live（同页快照，可能滞后）
    # 教训（2026-11-22）：013 不来梅 jc 文件 1.46、odds 文件 1.49，用后者会把 EV 从
    #   0.8497 算成 0.8667，直接跨过 R-S18 的 0.85 门槛 —— 用旧价算 EV 会放过不合格的腿。
    # ⚠ 只开让球盘的场次（nspf 缺失）返回 None：让球 SP 不能乘胜平负概率。
    #   反例（本批自查）：006 巴萨让球-2 的让球胜 2.00 若当主胜用，p(主胜)=78.7% 会
    #   算出 EV=1.5745 的假值，只靠 R-S16 的 gap 侥幸拦住。
    def jc_sp(m, v):
        n = m.get('nspf')
        if n and n.get('3'):
            return [float(n['3']), float(n['1']), float(n['0'])]
        if m.get('spf') and not n:
            return None          # 仅让球盘，不可进胜平负池
        return v['eu']['jc_live']

    # 已开赛过滤：开赛时间按「批次日期 + 时间」，时间 <06:00 视为次日
    def kicked_off(m):
        t = (m.get('time') or '').strip()
        if not t or ':' not in t:
            return False
        try:
            hh, mm = [int(x) for x in t.split(':')[:2]]
        except ValueError:
            return False
        d = datetime.datetime.strptime(m.get('date', date), '%Y-%m-%d')
        if hh < 6:
            d += datetime.timedelta(days=1)
        return datetime.datetime.now() >= d.replace(hour=hh, minute=mm)

    print('=' * 120)
    print('%s %s 三方对照闸门（亚盘 × 欧赔 × 基本面）' % (date, batch))
    print('  口径：亚盘以「盘口线变动」为主信号、水位为辅；欧赔以「主胜概率变动 ≥2pp」为有方向；基本面取 bias 字段')
    print('=' * 120)
    print('%-8s %-15s %-11s %-7s %-13s %-6s %-6s %-5s %s' %
          ('编号', '对阵', '盘口线变', '主水变', '欧赔主胜', '亚盘', '欧赔', '基本面', '判定'))
    print('-' * 120)

    for m in ms:
        no = m['num']
        if no in ex:
            print('%-8s %-15s — 不参与：%s' % (no, (m['home'] + 'v' + m['away'])[:15], ex[no].get('reason', '')))
            continue
        if not ignore_kickoff and kicked_off(m):
            print('%-8s %-15s — 已开赛（%s），不可下注' % (no, (m['home'] + 'v' + m['away'])[:15], m.get('time', '')))
            continue
        v = oj.get(m.get('fid'))
        rec = fd.get(no, {})
        bias = (rec.get('bias') or '').strip()
        if not v or not v.get('ah_live') or not v.get('eu', {}).get('avg_live'):
            print('%-8s %-15s ✗ 缺赔率（先跑 fetch_500odds.py）' % (no, (m['home'] + 'v' + m['away'])[:15]))
            continue
        ah, ai, eu = v['ah_live'], v['ah_init'], v['eu']
        live, init = eu['avg_live'], eu['avg_init']
        p, _ = devig(live)
        p0, _ = devig(init)
        line, line0 = (ah.get('line') or 0), (ai.get('line') or 0)
        hw, hw0 = ah.get('hw'), ai.get('hw')
        aw, aw0 = ah.get('aw'), ai.get('aw')      # 下盘（客队）水位，恒定禁区要用
        dl = line - line0
        dw = (hw - hw0) if (hw is not None and hw0 is not None) else 0.0
        daw = (aw - aw0) if (aw is not None and aw0 is not None) else 0.0
        dph = (p[0] - p0[0]) * 100

        # 亚盘方向（2026-12-05 改，R-S13 落实）：
        #   旧实现「线不变时看主水」是 12-04 周五010 出错的直接原因（主水+0.112 被当方向）。
        #   全量 146,882 场（2020 后线不变样本 26,402）验证结论：
        #     · 主水升 ≥+0.10：同欧赔概率桶内主胜率低 4~7pp（45-50% 桶 41.4% vs 47.4%），
        #       7 个桶 6 个同号 → 真信号，但它是【概率修正器】，不是【方向】（主胜仍 37.7% 居首）；
        #     · 主水降 ≤-0.10：各桶差值方向混乱 → 噪声，不得当方向用。
        #   → 线不动时 ah_dir 一律 0；主水大升只在 EV 计算时下调主胜 p（R-S23）。
        # 2026-12-05 22:50 停用（老板否决「用错误规则推串子」）：
        #   「让球线变动＝方向」（旧 R-S1/R-S13 的主条款）与本库第五节结论直接冲突——
        #   14.6 万场验证：升盘必出、下盘优势、欧亚背离在 2020 年后全部归零。
        #   线变只是市场仓位，不具备预测力。ah_dir 永久退出方向投票，只保留展示与水位修正。
        #   12-05 的 005 就是这个错：靠「客让 −0.25→−0.50」凑出第三票升成三方一致，结果 0:3。
        water_pen = 0.0
        # 2026-12-13 二次修正（48,467 场初盘+终盘配对，KB 第 E 节）：
        #   原实现「升盘即 +1、降盘即 −1」是**跨深度混算**，而初盘深度本身决定基准主胜率
        #   （小盘 39.0% / 中盘 49.9% / 大盘 61.2%，差 22pp），必须同深度内比较。
        #   实测增量（相对同深度平盘）：
        #     小盘≤0.5 升盘  +2.4pp（6/7 季正）→ 唯一可给 +1
        #     中盘0.75-1 降盘 −4.7pp（7/7 季负）→ 唯一可给 −1
        #     中盘升盘 −0.3 / 大盘升盘 −1.1 / 小盘降盘 −0.8 → 全部视为 0（噪声）
        #   深盘升盘另记「赢球输盘」：主胜 60.1% 不减，但上盘赢盘仅 45.6%、ROI −10.15%（7/7 季负），
        #   只禁追让球/大胜，不推「主队不胜」。
        depth0 = abs(line0)
        # 2026-12-13 二次修正：升/降盘必须按【上盘让球幅度】判，不能按 line 数值增减。
        #   500 口径：正 = 主队让球；负 = 主队受让（客队让球）。
        #   反例（12-13 周日016 霍芬海姆vs拜仁）：line0=-1.25 → line=-0.5，
        #   即拜仁让球从 1.25 降到 0.5 = 降盘（看淡拜仁），但 dl=+0.75>0，
        #   旧写法判成「升盘」→ 方向整体反向。按绝对值比较才是对的。
        same_side = (line0 * line) > 0
        is_up = is_down = False
        if line0 == 0 and line != 0:
            # 平手盘变有让球：方向由谁成为上盘决定
            same_side = True
            is_up = line > 0        # 平手 → 主队让球 = 主队成上盘 = 升盘（好主）
            is_down = line < 0      # 平手 → 客队让球 = 客队成上盘 = 降盘（淡主）
        elif same_side:
            if abs(line) > abs(line0) + 1e-9:
                is_up = True
            elif abs(line) < abs(line0) - 1e-9:
                is_down = True
        # 2026-12-15 三次修正：ah_dir 的符号必须按【上盘归属】取，不能假定主队即上盘。
        #   38,550 场按 upper 拆分（system/ah_move_split.py）：
        #     主队让球：小盘升盘 主胜 +6.5pp ／ 中盘降盘 −6.3pp
        #     客队让球：小盘升盘 主胜 −3.8pp ／ 中盘降盘 +1.2pp
        #   → 统一成「升盘=好上盘、降盘=淡上盘」，换算到主胜要按上盘归属翻符号。
        #   反例（12-14 周一004 赫尔城2:0热刺）：初盘 -0.75→终盘 -0.5（客让降盘），
        #   旧代码固定给 -1（淡主），结果刚好判反。
        if line0 == 0:
            upper = 'H' if line > 0 else 'A'
        else:
            upper = 'H' if line0 > 0 else 'A'
        sgn = 1 if upper == 'H' else -1     # 上盘方向 → 主胜方向
        if is_up and depth0 <= 0.5:
            ah_dir = 1 * sgn                # R-A2 小盘升盘：好上盘
        elif is_down and (0.75 - 1e-9) <= depth0 <= (1.0 + 1e-9):
            ah_dir = -1 * sgn               # R-A1 中盘降盘：淡上盘
        else:
            ah_dir = 0
        ah_note = ''
        if is_up and depth0 >= 1.25:
            ah_note = '·深盘升盘禁追让球'   # R-A3
        elif not is_up and not is_down and same_side:
            if dw >= 0.10:
                water_pen = WATER_PEN_PP       # R-A4：盘口不动 + 上盘升水≥0.10 → 买主胜 p −2.9pp
            elif dw <= -0.10:
                # 2026-12-13 001 广岛 3:1 鹿岛 实证：线不动 + 上盘降水>0.10 → 弱好主
                #   数据：该档主胜 45.6%、上盘赢盘 52.9%、ROI −1.9%（水位各档最好，但仍负）
                #   分季未验 → 只标注、不改方向，等 20 条样本再定
                ah_note = '·弱好主(上盘降水%.2f，+0.9pp未验)' % abs(dw)
        eu_dir = 1 if dph > PROB_EPS else (-1 if dph < -PROB_EPS else 0)
        fu_dir = {'主': 1, '客': -1, '中': 0}.get(bias, None)

        # 2026-12-13 重建：按原计划第 3 步「亚盘 + 欧赔同向 = 方向成立」。
        # 2026-12-13 二次修订（KB E8，38,661 场七季）：
        #   · 同向（亚+欧）             → ★★ 方向成立
        #   · 仅欧赔有向（亚盘线不动）   → ★  方向成立（好主 +3.0pp / 淡主 −4.6pp，7/7 季）
        #   · 仅亚盘有向（欧赔静止）     → ◎  不成立（分季符号乱跳）
        #   · 反向背离（欧降亚退/欧升亚进）→ ⚠ 真实市场仅 17/38,661，遇到先查数据源
        #   · 双静止                     → ⚠  无方向
        # 硬线：方向成立 ≠ 有 edge。全部组合校准超额都在 ±1pp 内，
        #       EV 一律按收盘去水概率算，禁止因「信号强」给 p 加成。
        if ah_dir == 0 and eu_dir == 0:
            verdict = '⚠双静止·无方向'
        elif ah_dir == 0:
            verdict = '★仅欧赔有向·成立'
        elif eu_dir == 0:
            verdict = '◎仅亚盘有向·不成立'
        elif ah_dir != eu_dir:
            verdict = '⚠盘赔反向背离·先查数据'
        else:
            verdict = '★★亚盘欧赔同向'

        if verdict == '★★亚盘欧赔同向':
            d = ah_dir
        elif verdict == '★仅欧赔有向·成立':
            d = eu_dir
        else:
            d = 0

        arrow = {-1: '淡主', 0: '—', 1: '好主'}
        print('%-8s %-15s %-11s %+6.3f %6.1f%%(%+5.1f) %-6s %-6s %-5s %s' % (
            no, (m['home'] + 'v' + m['away'])[:15],
            ('%s(%+.2f)' % (ah.get('desc', ''), dl))[:11], dw, p[0] * 100, dph,
            arrow[ah_dir], arrow[eu_dir], bias or '缺', verdict + ah_note))

        # v4.2：judge 快照（供 dircheck 统计方向命中率，唯一口径）
        try:
            _spf = jc_sp(m, v)
        except Exception:
            _spf = None
        if d != 0 and _spf is not None:
            _ix = 0 if d > 0 else 2
            _ev = round(p[_ix] * _spf[_ix], 4)
            _sp, _pp = _spf[_ix], round(p[_ix] * 100, 2)
        else:
            _ev = _sp = _pp = None
        judged.append(dict(no=no, home=m['home'], away=m['away'], verdict=verdict,
                           dir=('主' if d > 0 else ('客' if d < 0 else '—')),
                           dph=round(dph, 3), sp=_sp, p=_pp, ev=_ev,
                           league=m.get('league', '')))

        # 进池（2026-12-13 修订）：同向 + 仅欧赔有向 两类都做价格体检（R-S1 / R-A5）
        if verdict in ('★★亚盘欧赔同向', '★仅欧赔有向·成立'):
            sp = jc_sp(m, v)
            if sp is None:
                print('%-8s %-15s — 竞彩只开让球盘，不进胜平负串关池（让球盘另算）'
                      % (no, (m['home'] + 'v' + m['away'])[:15]))
                continue
            pool.append((no, m, d, p, live, eu, sp, verdict, water_pen))
        else:
            # v4.1（2026-12-16 19:30 老板定）必出 2串1：方向不成立的场次也收集，供强制补腿
            try:
                sp_f = jc_sp(m, v)
            except Exception:
                sp_f = None
            if sp_f is not None:
                evs = [p[i] * sp_f[i] for i in range(3)]
                j = max(range(3), key=lambda i: evs[i])
                anycand.append((no, m, ['主胜', '平局', '客胜'][j], sp_f[j], evs[j], p[j], verdict))
                if abs(dph) >= 0.75 * PROB_EPS:
                    i2 = 0 if dph > 0 else 2
                    near.append((no, m, '主胜' if i2 == 0 else '客胜', sp_f[i2],
                                 p[i2] * sp_f[i2], p[i2], verdict, dph))

    print('-' * 120)
    n1 = sum(1 for x in pool if x[7] == '★★亚盘欧赔同向')
    n2 = sum(1 for x in pool if x[7] == '★仅欧赔有向·成立')
    print('\n【可推池】同向 %d 场 + 仅欧赔有向 %d 场 = %d 场（R-S1 / R-A5）' % (n1, n2, len(pool)))
    print('  池内：%s' % ('、'.join('%s%s' % (x[0], '★★' if x[7].startswith('★★') else '★') for x in pool) or '无'))
    if not pool:
        print('  → 今日无可推场次（无盘赔同向），按规则弃场。')

    # 可推池里逐场挑腿
    legs = []
    observed = []          # H15 已于 2026-12-05 撤线：★两项一致 只登记不入串关
    rejected = []          # 2026-12-05 老板要求：被拦的腿也要给出来，不许只丢「全批弃场」四个字
    if pool:
        print('\n【可推池逐腿价格体检】')
        for no, m, d, p, live, eu, sp, vd, pen in pool:
            idx = 0 if d > 0 else 2
            lab = '主胜' if d > 0 else '客胜'
            p_use = p[idx]
            pen_tag = ''
            if d > 0 and pen > 0:
                p_use = max(p[idx] - pen / 100.0, 0.01)
                pen_tag = '［R-S23 主水大升 p−%.0fpp］' % pen
            ev = p_use * sp[idx]
            gap = (sp[idx] / live[idx] - 1) * 100
            fails = []
            warns = []
            need_ev = EV_FLOOR
            # 2026-12-18 修订（对齐知识库 R-S8 v5.1）：
            #   · R-S8b 单腿 EV → **不再硬拦**，降级为标注。
            #     实测 1,875 场：EV 上限 = 返奖率 0.8879，结构上不可能 ≥1.00；
            #     旧值 EV_FLOOR=1.00 会拦掉 100% 腿 → 系统必然全批空仓。
            #   · R-S16 gap>+10% → **保留硬拦**（竞彩明显高于欧赔公平价 = 异常盘）
            #   · R-S14 p<20%   → 保持标注（p 只是概率水平，不构成方向否决）
            if ev < EV_WARN:
                warns.append('R-S8b EV=%.3f 偏低(仅列示,不否决)' % ev)
            if gap > 10: fails.append('R-S16 gap>+10%')
            if p_use < 0.20:
                warns.append('低概率 p=%.1f%%' % (p_use * 100))
            tag = ('［' + '／'.join(warns) + '］') if warns else ''
            print('  %s %s %s %.2f  p=%.1f%%  EV=%.4f  gap=%+.1f%%  %s%s%s' % (
                no, (m['home'] + 'vs' + m['away'])[:18], lab, sp[idx], p_use * 100, ev, gap,
                '✔ 入池' if not fails else '✗ ' + '／'.join(fails), tag, pen_tag))

            if not fails:
                legs.append((no, m, lab, sp[idx], ev, p_use))
            else:
                rejected.append(dict(no=no, m=m, lab=lab, sp=sp[idx], ev=ev, p=p_use,
                                     gap=gap, fails=fails, need_ev=need_ev, pen_tag=pen_tag))

    # 2026-12-13：观察区随 R-S26 作废一并取消——原计划里只有「同向成立 / 背离不判」两档，
    #   没有「单边有向但有价格就登记」这个中间态。

    # 次优参考腿（老板 2026-12-05 要求）：被门槛拦下的腿也列出来，写清拦在哪、差多少
    if rejected:
        print('\n【次优参考腿 · 被门槛拦下，不建议下注，仅供判断】')
        rejected.sort(key=lambda x: -x['ev'])
        for r in rejected[:4]:
            need_p = r['need_ev'] / r['sp'] * 100          # 达标所需概率
            short = need_p - r['p'] * 100
            why = '／'.join(r['fails'])
            print('  %s %s %s %.2f  p=%.1f%%  EV=%.4f  ✗ %s%s' % (
                r['no'], (r['m']['home'] + 'vs' + r['m']['away'])[:18], r['lab'],
                r['sp'], r['p'] * 100, r['ev'], why, r['pen_tag']))
            if short > 0:
                print('      → 若要达标（EV≥%.2f）需 p≥%.1f%%，当前 %.1f%%，缺口 %.1fpp；'
                      '或等 SP 升到 %.2f 以上' % (r['need_ev'], need_p, r['p'] * 100, short, r['need_ev'] / r['p']))
            else:
                print('      → EV 已达线，被非价格条款拦下（见上方拦因），价格本身可接受')
        print('  ★ 提醒：这些腿的方向判断本身成立，只是价格不够。买它们＝接受负期望，长期必亏。')

    # ===== v4.3 必出 2串1：方向主导（2026-12-17 14:25 老板否决 v4.2 纯 EV 选法）=====
    #   v4.2 把「每场三个结果取 EV 最高」→ 001/008 变成客胜（13.7%/31.2% 低概率方向），
    #   等于越过亚盘/欧赔方向层。老板判：唯 EV 论危险，必须方向主导。
    #   v4.3 = 回滚 v4.1 的补腿阶梯：可推池方向腿(按EV) → 方向接近成立(按EV) → 其余场次(按EV);
    #   **永不允许取方向相反的结果**（可推池场次只认方向指向的那一侧）。
    forced = None
    if True:  # v5.1：始终按方向候选构建并在其中选「命中率乘积最大」的一对
        cands = []
        for lg in legs:
            cands.append(dict(no=lg[0], m=lg[1], lab=lg[2], sp=lg[3], ev=lg[4],
                              p=lg[5], src='可推池（EV 仅列示）'))
        used = {c['no'] for c in cands}
        for r in sorted(rejected, key=lambda x: -x['ev']):
            if r['no'] in used:
                continue
            cands.append(dict(no=r['no'], m=r['m'], lab=r['lab'], sp=r['sp'], ev=r['ev'],
                              p=r['p'], src='可推池方向腿'))
            used.add(r['no'])
        for x in sorted(near, key=lambda y: -y[4]):
            if x[0] in used:
                continue
            cands.append(dict(no=x[0], m=x[1], lab=x[2], sp=x[3], ev=x[4], p=x[5],
                              src='方向接近成立（位移 %+.2fpp）' % x[7]))
            used.add(x[0])
        for x in sorted(anycand, key=lambda y: -y[4]):
            if x[0] in used:
                continue
            cands.append(dict(no=x[0], m=x[1], lab=x[2], sp=x[3], ev=x[4], p=x[5],
                              src='其余场次EV最高（补充·无方向）'))
            used.add(x[0])
        if len(cands) >= 2:
            best = None
            for i in range(len(cands)):
                for j in range(i + 1, len(cands)):
                    if cands[i]['no'] == cands[j]['no']:
                        continue
                    val = cands[i]['p'] * cands[j]['p']
                    if best is None or val > best[0]:
                        best = (val, cands[i], cands[j])
            if best:
                forced = (best[1], best[2])

    if show_parlay and len(legs) >= 2:
        print('\n【2串1 组合（v5.1：取两腿命中率乘积最大，EV 仅列示）】')
        cand = []
        for i in range(len(legs)):
            for j in range(i + 1, len(legs)):
                if legs[i][0] == legs[j][0]: continue
                ev = legs[i][4] * legs[j][4]
                if ev >= PARLAY_REDUCE:
                    cand.append((ev, legs[i], legs[j]))
        cand.sort(reverse=True)
        if not cand:
            print('  今日无组合达到降注线 %.2f（最优两腿联合 EV %.4f）→ 按 R-S6 弃场'
                  % (PARLAY_REDUCE, max([a[4] * b[4] for a, b in itertools.combinations(legs, 2)])))
        else:
            print('  ⚠ 联合 EV <1.0 即长期负期望：50 元注的期望亏损 = 50×(1−EV) 元。')
        for ev, a, b in cand[:5]:
            tag = '✔ 可出手' if ev >= PARLAY_FLOOR else '△ 降注/单腿'
            print('  EV %.4f  %s %s %.2f × %s %s %.2f = %.2f  命中 %.1f%%  50元期望回收 %.1f 元  %s' % (
                ev, a[0], a[2], a[3], b[0], b[2], b[3], a[3] * b[3], a[5] * b[5] * 100, ev * 50, tag))
    elif show_parlay and len(legs) == 1:
        a = legs[0]
        print('\n【2串1：凑不出串】只有 1 条腿过线 → %s %s %s %.2f（EV %.4f）' % (a[0], a[1]['home'], a[2], a[3], a[4]))
        print('  → 竞彩单关很少开，实战等于无法下注。**本条腿单独记录，不入串关统计。**')
        print('  → 若当天确实开单关：EV %.4f 仍<1.0，属负期望，只建议小额或纸面跟踪。' % a[4])
    elif show_parlay and not legs and forced is None:
        print('\n【今日无腿过线 → 全批弃场】')
        print('  → 结论不是「今天没比赛」，是「今天所有方向的价格都跑不过 12.2% 抽水」。')

    # ==== 裁决 v5.1（2026-12-17 17:50 老板定）：由系统做决定 ====
    # 老板原话：竞彩赔率就是精算出来的负期望，不要在意；都由你做决定。
    # 决定规则：方向成立腿优先（可推池方向腿→方向接近→其余），2串1 取「命中率乘积最大」；
    #   EV 只列示、不作否决。没有 2 条可成串的腿才空仓。
    print('\n' + '=' * 120)
    print('【裁决 v5.1】竞彩赔率是精算负期望（不作否决）；系统决定：方向成立腿中取「两腿命中率乘积最大」的 2串1')
    if forced:
        fa, fb = forced
        comb_ev = fa['ev'] * fb['ev']
        print('  ✔ 决定：2串1  %s %s %s %.2f  ×  %s %s %s %.2f' % (
            fa['no'], fa['m']['home'] + 'v' + fa['m']['away'], fa['lab'], fa['sp'],
            fb['no'], fb['m']['home'] + 'v' + fb['m']['away'], fb['lab'], fb['sp']))
        print('    组合赔率 %.2f ｜ 命中概率 %.1f%% ｜ 100元期望回收 %.1f 元（EV %.4f，仅列示）' % (
            fa['sp'] * fb['sp'], fa['p'] * fb['p'] * 100, comb_ev * 100, comb_ev))
        print('    腿1 来源：%s（p %.1f%%）｜ 腿2 来源：%s（p %.1f%%）' % (
            fa['src'], fa['p'] * 100, fb['src'], fb['p'] * 100))
        print('    依据：不选 EV 最大那对（EV 差 1-2 个点都在误差内），选命中率乘积最大——先求「常中」。')
        print('    注码：最小注，输了不补仓。')
    elif legs:
        a = legs[0]
        print('  ✔ 只有 1 条过线腿：%s %s %s %.2f（p %.1f%%）→ 有单关打单关；无单关不能成串 → 不出。' % (
            a[0], a[1]['home'] + 'v' + a[1]['away'], a[2], a[3], a[5] * 100))
    else:
        print('  ✗ 无可成串场次（方向场次不足 2 场）→ 空仓。')
    print('=' * 120)

    # v4.2：写 judge 快照（按 no 合并，分批也安全）
    try:
        jf = os.path.join(SYS, 'judge_%s.json' % date.replace('-', ''))
        old = {}
        if os.path.exists(jf):
            old = json.load(open(jf, encoding='utf-8'))
        for x in judged:
            old[x['no']] = x
        json.dump(old, open(jf, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception as e:
        print('  (judge 写盘失败: %s)' % e)
    return pool, legs


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(0)
    date = sys.argv[1]
    batch = sys.argv[sys.argv.index('--batch') + 1] if '--batch' in sys.argv else ''
    tri(date, batch, '--parlay' in sys.argv, '--historic' in sys.argv)
