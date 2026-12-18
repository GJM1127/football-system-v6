# -*- coding: utf-8 -*-
"""
玄学独立验证层 —— 梅花易数（时间起卦）+ 京房纳甲六爻（世应旺衰）
规则全部显式声明、可复现。不依赖任何随机数。

【梅花易数层】
1. 起卦：以开球时刻（北京时间）起卦
   上卦数 = (年支数 + 农历月 + 农历日) mod 8，余0取8  -> 先天八卦数
   下卦数 = (年支数 + 农历月 + 农历日 + 时支数) mod 8，余0取8
   动爻   = (年支数 + 农历月 + 农历日 + 时支数) mod 6，余0取6
2. 体用：动爻所在卦为「用」（客队），另一卦为「体」（主队）
3. 生克计分（体=主队，用=客队）：
   用生体 +2（客生主，主大吉） | 体克用 +1（主小吉） | 比和 0（均势，偏平）
   体生用 -1（主泄气）        | 用克体 -2（客大吉）
4. 变卦：动爻阴阳爻变，得变卦。变卦体用关系按 0.5 权重叠加（代表事态最终走向）
5. 卦气：体卦五行得月令之气 +0.5，失令 -0.5
6. 判定：合计 > +0.75 主胜倾向；< -0.75 客胜倾向；其间 平局倾向

【六爻层（京房纳甲）】
1. 装卦：按京房纳甲表为六爻配干支；按京房八宫定卦宫与世应
2. 六亲：以卦宫五行为「我」，同我兄弟 / 我生子孙 / 生我父母 / 我克妻财 / 克我官鬼
3. 旺衰：月令（按节气定月建）+ 日辰双重量纲
   月令：旺+2 相+1 休0 囚-1 死-2
   日辰：生扶+1.5 同气+1 耗泄-0.5 克-1.5
4. 世爻=主队，应爻=客队；动爻生克世应另计 ±1
5. 判定：世强-应强 > +1.5 主胜；< -1.5 客胜；其间 平

【合并】两法各自给出 主/平/客 倾向，分数相加后归一为玄学总分。
"""
import json, datetime, os
from lunardate import LunarDate

BASE = os.path.dirname(os.path.abspath(__file__))

# ---------- 基础常量 ----------
# 卦以 (初爻,二爻,三爻) 自下而上表示，1=阳 0=阴
TRIG = {
    1: ('乾', (1,1,1), '金'), 2: ('兑', (1,1,0), '金'), 3: ('离', (1,0,1), '火'),
    4: ('震', (1,0,0), '木'), 5: ('巽', (0,1,1), '木'), 6: ('坎', (0,1,0), '水'),
    7: ('艮', (0,0,1), '土'), 8: ('坤', (0,0,0), '土'),
}
TRIG_NAME2NUM = {v[0]: k for k, v in TRIG.items()}

ZHI_NUM = {'子':1,'丑':2,'寅':3,'卯':4,'辰':5,'巳':6,'午':7,'未':8,'申':9,'酉':10,'戌':11,'亥':12}
ZHI_WX  = {'子':'水','丑':'土','寅':'木','卯':'木','辰':'土','巳':'火','午':'火',
           '未':'土','申':'金','酉':'金','戌':'土','亥':'水'}
GAN_WX  = {'甲':'木','乙':'木','丙':'火','丁':'火','戊':'土','己':'土','庚':'金','辛':'金','壬':'水','癸':'水'}
GAN = '甲乙丙丁戊己庚辛壬癸'; ZHI = '子丑寅卯辰巳午未申酉戌亥'

# 五行生克
SHENG = {'木':'火','火':'土','土':'金','金':'水','水':'木'}   # A 生 B
KE     = {'木':'土','土':'水','水':'火','火':'金','金':'木'}   # A 克 B

# 京房纳甲：卦 -> (内卦三爻干支[初,二,三], 外卦三爻干支[四,五,上])
NAJIA = {
    '乾': (['甲子','甲寅','甲辰'], ['壬午','壬申','壬戌']),
    '坎': (['戊寅','戊辰','戊午'], ['戊申','戊戌','戊子']),
    '艮': (['丙辰','丙午','丙申'], ['丙戌','丙子','丙寅']),
    '震': (['庚子','庚寅','庚辰'], ['庚午','庚申','庚戌']),
    '巽': (['辛丑','辛亥','辛酉'], ['辛未','辛巳','辛卯']),
    '离': (['己卯','己丑','己亥'], ['己酉','己未','己巳']),
    '兑': (['丁巳','丁卯','丁丑'], ['丁亥','丁酉','丁未']),
    '坤': (['乙未','乙巳','乙卯'], ['癸丑','癸亥','癸酉']),
}

# 京房八宫六十四卦：宫 -> [(卦名, 上卦, 下卦), ...]  顺序即八纯/一世/二世/三世/四世/五世/游魂/归魂
BAGONG = {
    '乾': [('乾为天','乾','乾'),('天风姤','乾','巽'),('天山遁','乾','艮'),('天地否','乾','坤'),
           ('风地观','巽','坤'),('山地剥','艮','坤'),('火地晋','离','坤'),('火天大有','离','乾')],
    '坎': [('坎为水','坎','坎'),('水泽节','坎','兑'),('水雷屯','坎','震'),('水火既济','坎','离'),
           ('泽火革','兑','离'),('雷火丰','震','离'),('地火明夷','坤','离'),('地水师','坤','坎')],
    '艮': [('艮为山','艮','艮'),('山火贲','艮','离'),('山天大畜','艮','乾'),('山泽损','艮','兑'),
           ('火泽睽','离','兑'),('天泽履','乾','兑'),('风泽中孚','巽','兑'),('风山渐','巽','艮')],
    '震': [('震为雷','震','震'),('雷地豫','震','坤'),('雷水解','震','坎'),('雷风恒','震','巽'),
           ('地风升','坤','巽'),('水风井','坎','巽'),('泽风大过','兑','巽'),('泽雷随','兑','震')],
    '巽': [('巽为风','巽','巽'),('风天小畜','巽','乾'),('风火家人','巽','离'),('风雷益','巽','震'),
           ('天雷无妄','乾','震'),('火雷噬嗑','离','震'),('山雷颐','艮','震'),('山风蛊','艮','巽')],
    '离': [('离为火','离','离'),('火山旅','离','艮'),('火风鼎','离','巽'),('火水未济','离','坎'),
           ('山水蒙','艮','坎'),('风水涣','巽','坎'),('天水讼','乾','坎'),('天火同人','乾','离')],
    '坤': [('坤为地','坤','坤'),('地雷复','坤','震'),('地泽临','坤','兑'),('地天泰','坤','乾'),
           ('雷天大壮','震','乾'),('泽天夬','兑','乾'),('水天需','坎','乾'),('水地比','坎','坤')],
    '兑': [('兑为泽','兑','兑'),('泽水困','兑','坎'),('泽地萃','兑','坤'),('泽山咸','兑','艮'),
           ('水山蹇','坎','艮'),('地山谦','坤','艮'),('雷山小过','震','艮'),('雷泽归妹','震','兑')],
}
GONG_WX = {'乾':'金','兑':'金','震':'木','巽':'木','坎':'水','离':'火','艮':'土','坤':'土'}
# 每宫八卦的世爻位置（1=初爻 ... 6=上爻），应爻 = 世爻 ± 3
SHI_POS = [6, 1, 2, 3, 4, 5, 4, 3]
# 反查表： (上卦,下卦) -> (卦名, 宫, 宫内序号)
HEX_LOOKUP = {}
for _g, _lst in BAGONG.items():
    for _i, (_nm, _up, _lo) in enumerate(_lst):
        HEX_LOOKUP[(_up, _lo)] = (_nm, _g, _i)


def hex_name(up, lo):
    return HEX_LOOKUP[(up, lo)][0]


# ---------- 干支 / 节气 ----------
def jdn(y, m, d):
    a = (14 - m) // 12; yy = y + 4800 - a; mm = m + 12 * a - 3
    return d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - yy // 100 + yy // 400 - 32045


def day_ganzhi(y, m, d):
    n = (jdn(y, m, d) + 49) % 60
    return GAN[n % 10] + ZHI[n % 12]


def year_ganzhi(y):
    n = (y - 4) % 60
    return GAN[n % 10] + ZHI[n % 12]


# 节气近似（公历日），用于定月建：立春后寅月 ... 大雪后子月
JIEQI = [(2,4,'寅'),(3,6,'卯'),(4,5,'辰'),(5,6,'巳'),(6,6,'午'),(7,7,'未'),
         (8,8,'申'),(9,8,'酉'),(10,8,'戌'),(11,7,'亥'),(12,7,'子'),(1,6,'丑')]


def month_zhi(y, m, d):
    """按节气定月建地支。12月7日大雪后为子月，1月6日小寒后为丑月。"""
    if m == 1:
        return '丑' if d >= 6 else '子'
    best = '子'
    for (jm, jd, z) in sorted(JIEQI[:-1]):      # 排除 1 月条目，否则 (12,18)>=(1,6) 会误判为丑
        if (m, d) >= (jm, jd):
            best = z
    return best


def hour_zhi(h):
    """时辰地支：23-1子, 1-3丑, 3-5寅, 5-7卯, 7-9辰, 9-11巳, 11-13午, 13-15未, 15-17申, 17-19酉, 19-21戌, 21-23亥"""
    return ZHI[((h + 1) // 2) % 12]


# 简体笔画表（仅覆盖本次 16 场竞彩官方队名用字；拉丁字母按 1 画计）
BH = {'贝':4,'红':6,'星':9,'特':10,'拉':8,'布':5,'宗':8,'温':12,'中':4,'日':4,'德':15,
      '兰':5,'阿':7,'木':4,'图':8,'斯':12,'海':10,'杜':7,'克':7,'亚':6,'大':3,'米':6,
      '尔':5,'比':4,'北':5,'西':6,'库':7,'奥':12,'皮':5,'摩':15,'纳':7,'哥':10,'色':6,
      '小':3,'鬼':9,'根':10,'贾':10,'赫':14,'塔':12,'费':9,'悉':11,'尼':5,'珀':9,'兹':9,
      '纽':7,'伦':6,'堡':12,'弗':5,'洛':9,'诺':10,'齐':6,'格':10,'夫':4,'拜':9,'仁':4,
      '不':4,'来':7,'梅':11,'罗':8,'姆':8,'谢':12,'菲':11,'联':12,'华':6,'新':13,'英':8}


def bihua(name):
    s = 0
    for ch in name:
        s += BH.get(ch, 1)
    return s


# ---------- 梅花易数 ----------
def meihua(dt, home='', away='', seq=0, mode='time'):
    """起卦。mode:
    'time'      纯时间起卦（年支+农历月+日 -> 上卦；+时支 -> 下卦；总和 mod 6 -> 动爻）
    'time_name' 时间加队名笔画（竞技占测变体）
    'time_seq'  时间加场次序号报数（经典「时间加报数」变体）
    注意：纯时间起卦下，同时刻开球的多场比赛必然同卦，无区分度。"""
    y, m, d, hh = dt.year, dt.month, dt.day, dt.hour
    ygz = year_ganzhi(y)
    yn = ZHI_NUM[ygz[1]]
    lunar = LunarDate.fromSolarDate(y, m, d)
    lm, ld = lunar.month, lunar.day
    hz = hour_zhi(hh); hn = ZHI_NUM[hz]
    hb, ab = bihua(home), bihua(away)

    if mode == 'time':
        up_n = (yn + lm + ld) % 8 or 8
        lo_n = (yn + lm + ld + hn) % 8 or 8
        dong = (yn + lm + ld + hn) % 6 or 6
    elif mode == 'time_name':
        up_n = (yn + lm + ld + hb) % 8 or 8
        lo_n = (yn + lm + ld + hn + ab) % 8 or 8
        dong = (yn + lm + ld + hn + hb + ab) % 6 or 6
    else:  # time_seq
        up_n = (yn + lm + ld + seq) % 8 or 8
        lo_n = (yn + lm + ld + hn + seq) % 8 or 8
        dong = (yn + lm + ld + hn + seq) % 6 or 6

    up = TRIG[up_n]; lo = TRIG[lo_n]
    ben = (up[0], lo[0])

    # 动爻变卦
    lines = list(lo[1]) + list(up[1])          # 自下而上 6 爻
    lines[dong - 1] ^= 1
    new_lo = tuple(lines[0:3]); new_up = tuple(lines[3:6])
    lo2n = {v[1]: k for k, v in TRIG.items()}
    up2, lo2 = TRIG[lo2n[new_up]], TRIG[lo2n[new_lo]]
    bian = (up2[0], lo2[0])

    # 体用：动爻在下卦(1-3)则下卦为用，上卦为体
    if dong <= 3:
        ti, yong = up, lo; ti2, yong2 = up2, lo2
    else:
        ti, yong = lo, up; ti2, yong2 = lo2, up2

    def rel(ti_wx, yong_wx):
        """返回 (分值, 说明)。体=主队，用=客队"""
        if ti_wx == yong_wx:        return 0,   '体用比和'
        if SHENG[yong_wx] == ti_wx: return +2,  '用生体（客生主，主大吉）'
        if KE[ti_wx] == yong_wx:    return +1,  '体克用（主克客，主小吉）'
        if SHENG[ti_wx] == yong_wx: return -1,  '体生用（主泄气）'
        return -2, '用克体（客克主，客大吉）'

    s1, r1 = rel(ti[2], yong[2])
    s2, r2 = rel(ti2[2], yong2[2])
    mz = month_zhi(y, m, d); mw = ZHI_WX[mz]
    # 卦气：体卦五行得令/失令
    if ti[2] == mw:                qi, qitxt = +0.5, '体卦当令'
    elif SHENG[mw] == ti[2]:       qi, qitxt = +0.5, '月令生体'
    elif KE[mw] == ti[2]:          qi, qitxt = -0.5, '月令克体'
    elif KE[ti[2]] == mw:          qi, qitxt = -0.5, '体卦受制'
    else:                          qi, qitxt = 0.0,  '体卦平气'

    score = s1 + 0.5 * s2 + qi
    if score > 0.75:    tend = '主胜'
    elif score < -0.75: tend = '客胜'
    else:               tend = '平'

    return {
        'year_gz': ygz, 'lunar': '农历%d月%d日' % (lm, ld), 'hour_zhi': hz,
        'month_zhi': mz, 'day_gz': day_ganzhi(y, m, d),
        'up': up[0], 'lo': lo[0], 'dong': dong,
        'ben': hex_name(ben[0], ben[1]), 'bian': hex_name(bian[0], bian[1]),
        'ti': ti[0] + '(' + ti[2] + ')', 'yong': yong[0] + '(' + yong[2] + ')',
        'ti2': ti2[0] + '(' + ti2[2] + ')', 'yong2': yong2[0] + '(' + yong2[2] + ')',
        'rel_ben': r1, 'rel_bian': r2, 'qigua': qitxt,
        'score': round(score, 2), 'tend': tend,
    }


# ---------- 六爻 ----------
def liuyao(dt, dong, home='', away='', seq=0, mode='time'):
    y, m, d = dt.year, dt.month, dt.day
    mh = meihua(dt, home, away, seq, mode)
    up, lo = mh['up'], mh['lo']
    name, gong, idx = HEX_LOOKUP[(up, lo)]
    shi = SHI_POS[idx]; ying = shi + 3 if shi <= 3 else shi - 3
    gw = GONG_WX[gong]

    # 纳甲装卦
    inner, outer = NAJIA[lo][0], NAJIA[up][1]   # 下卦取内卦纳甲(初二三)，上卦取外卦纳甲(四五上)
    yaos = inner + outer   # 初..上
    lines = list(TRIG[TRIG_NAME2NUM[lo]][1]) + list(TRIG[TRIG_NAME2NUM[up]][1])

    def liuqin(yao_wx):
        if yao_wx == gw:            return '兄弟'
        if SHENG[gw] == yao_wx:     return '子孙'
        if SHENG[yao_wx] == gw:     return '父母'
        if KE[gw] == yao_wx:        return '妻财'
        return '官鬼'

    mz = month_zhi(y, m, d); mw = ZHI_WX[mz]
    dgz = day_ganzhi(y, m, d); dz = dgz[1]; dw = ZHI_WX[dz]

    def yue_score(w):
        # 月令旺相休囚死（以月令五行为「我」）：
        #   旺 = 与月令同气      相 = 月令生爻      休 = 爻生月令
        #   囚 = 爻克月令        死 = 月令克爻
        # 注意：囚是「爻克月令」KE[w]==mw，死是「月令克爻」KE[mw]==w，两者不可对调。
        if w == mw:            return 2,  '旺'
        if SHENG[mw] == w:     return 1,  '相'
        if SHENG[w] == mw:     return 0,  '休'
        if KE[w] == mw:        return -1, '囚'
        return -2, '死'

    def ri_score(w):
        if w == dw:            return 1.0,  '日辰同气'
        if SHENG[dw] == w:     return 1.5,  '日辰生扶'
        if KE[dw] == w:        return -1.5, '日辰克制'
        if SHENG[w] == dw:     return -0.5, '泄气'
        return -0.5, '耗气'

    rows = []
    for i in range(6):
        gz = yaos[i]; z = gz[1]; w = ZHI_WX[z]
        ys, ytxt = yue_score(w); rs, rtxt = ri_score(w)
        rows.append({'pos': i + 1, 'gz': gz, 'wx': w, 'line': '阳' if lines[i] else '阴',
                     'liuqin': liuqin(w), 'yue': ytxt, 'ri': rtxt,
                     'base': ys + rs, 'move': (i + 1 == dong)})

    # 动爻对世应的生克 ±1
    def move_effect(target_pos):
        s = 0; note = ''
        for r in rows:
            if not r['move']: continue
            w = r['wx']
            if SHENG[w] == rows[target_pos - 1]['wx']: s += 1; note = '动爻生'
            elif KE[w] == rows[target_pos - 1]['wx']:  s -= 1; note = '动爻克'
            else:                                       note = '动爻平'
        return s, note

    s_sh, n_sh = move_effect(shi)
    s_yi, n_yi = move_effect(ying)
    shi_score = rows[shi - 1]['base'] + s_sh
    yi_score  = rows[ying - 1]['base'] + s_yi
    diff = shi_score - yi_score
    if diff > 1.5:    tend = '主胜'
    elif diff < -1.5: tend = '客胜'
    else:             tend = '平'

    return {
        'name': name, 'gong': gong, 'gong_wx': gw, 'shi': shi, 'ying': ying,
        'month_zhi': mz, 'day_gz': dgz, 'dong': dong,
        'rows': rows, 'shi_gz': rows[shi - 1]['gz'], 'shi_qin': rows[shi - 1]['liuqin'],
        'shi_score': round(shi_score, 2), 'shi_note': n_sh,
        'ying_gz': rows[ying - 1]['gz'], 'ying_qin': rows[ying - 1]['liuqin'],
        'ying_score': round(yi_score, 2), 'ying_note': n_yi,
        'diff': round(diff, 2), 'tend': tend,
    }


# ---------- 合并 ----------
def total(mh, ly):
    m = mh['score']; l = ly['diff']
    # 梅花 [-3.5, 3.5]，六爻 diff 典型 [-5, 5]；统一缩放到 ±2
    norm = m + l * 0.4
    if norm > 0.6:    t = '主胜'
    elif norm < -0.6: t = '客胜'
    else:             t = '平'
    return round(norm, 2), t


if __name__ == '__main__':
    import sys
    # 定案方法只有 time_seq（时间 + 场次序号报数）。
    # 旧默认 'time'（纯时间起卦）已被否定：16 场里只有 5 个独立卦，同时刻开球必然同卦，无区分度。
    # 因此这里不再接受缺省参数，误用直接报错。
    MODE = sys.argv[1] if len(sys.argv) > 1 else 'time_seq'
    if MODE != 'time_seq':
        print('!! 只有 time_seq 是定案方法（时间起卦 + 场次序号报数）。')
        print('   纯时间起卦（time）已因无区分度被否定，队名笔画（time_name）一致率 37.5% 也在随机水平。')
        print('   用法：python gua.py            # 固定 time_seq')
        sys.exit(1)
    print('起卦模式：%s\n' % MODE)

    # 年份不能硬编码：从 jczq_list.json 的销售日期键取（形如 '2026-12-17'）
    try:
        with open(os.path.join(BASE, 'jczq_list.json'), encoding='utf-8') as f:
            _ks = [k for k in json.load(f).keys() if len(k) >= 4 and k[:4].isdigit()]
        YEAR = int(sorted(_ks)[0][:4]) if _ks else datetime.datetime.now().year
    except Exception:
        YEAR = datetime.datetime.now().year

    with open(os.path.join(BASE, 'model_out.json'), encoding='utf-8') as f:
        mo = json.load(f)
    out = {}
    for i, r in enumerate(mo):
        no = r['no']
        # 开球时间北京时间
        k = r['kickoff']
        dt = datetime.datetime.strptime('%d-%s' % (YEAR, k), '%Y-%m-%d %H:%M')
        mh = meihua(dt, r['home'], r['away'], i + 1, MODE)
        ly = liuyao(dt, mh['dong'], r['home'], r['away'], i + 1, MODE)
        norm, t = total(mh, ly)
        out[no] = {'seq': i + 1, 'home': r['home'], 'away': r['away'], 'kickoff': k,
                   'hb': bihua(r['home']), 'ab': bihua(r['away']),
                   'mh': mh, 'ly': ly, 'norm': norm, 'tend': t,
                   'model_dir': r['pick_name']}
    # 不再写 gua_out.json：该文件没有任何脚本读取，且按场次编号做键，
    # 一旦规则修正就成为过期数据（审计中实测 14/16 场是旧值），极易误用。
    # 权威来源是 gua_pool.json（由 pool.py add / rebuild 维护）。

    print('%-8s %-22s %s' % ('编号', '对阵', '梅花/六爻/综合 → 倾向   [模型]'))
    print('-' * 96)
    for no, r in out.items():
        mh, ly = r['mh'], r['ly']
        agree = '✔一致' if r['tend'] == r['model_dir'] else '✘分歧'
        print('%-8s %-22s %s%s%s=%.1f %s%s=%.1f → %s(%.2f) [%s] %s' % (
            no, r['home'] + ' vs ' + r['away'],
            mh['ben'], '变', mh['bian'], mh['score'],
            ly['name'], '世%d应%d' % (ly['shi'], ly['ying']), ly['diff'],
            r['tend'], r['norm'], r['model_dir'], agree))
    print()
    for no, r in out.items():
        mh, ly = r['mh'], r['ly']
        print('【%s】%s vs %s  %s %s' % (no, r['home'], r['away'], mh['lunar'], mh['day_gz'] + '日'))
        print('   梅花：上%s下%s 动%d爻 本卦%s → 变卦%s | 体%s 用%s | %s；%s；%s → %.2f %s' % (
            mh['up'], mh['lo'], mh['dong'], mh['ben'], mh['bian'], mh['ti'], mh['yong'],
            mh['rel_ben'], mh['rel_bian'], mh['qigua'], mh['score'], mh['tend']))
        print('   六爻：%s（%s宫%s）世%d%s%s[%s]%s 应%d%s%s[%s]%s 月建%s 日辰%s → 差%.2f %s' % (
            ly['name'], ly['gong'], ly['gong_wx'],
            ly['shi'], ly['shi_gz'], ly['shi_qin'], ly['shi_score'], ly['shi_note'],
            ly['ying'], ly['ying_gz'], ly['ying_qin'], ly['ying_score'], ly['ying_note'],
            ly['month_zhi'], ly['day_gz'], ly['diff'], ly['tend']))
