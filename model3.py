# -*- coding: utf-8 -*-
"""
竞彩足球预测模型 v3.0（最终版）
第1层 基本面：赛季主客场进失球（经验贝叶斯收缩）+ 同赛事近期状态
第2层 市场信号：去水隐含概率、亚盘/大小球、竞彩官方实时赔率
第3层 概率模型：双泊松 + Dixon-Coles
第5层 综合裁定：融合、EV、方向内比分、信心分级
"""
import json, math, re, os

BASE=os.path.dirname(os.path.abspath(__file__))
MD =json.load(open(os.path.join(BASE,"match_data.json"),encoding="utf-8"))
UE =json.load(open(os.path.join(BASE,"uecl_table.json"),encoding="utf-8"))
JCO=json.load(open(os.path.join(BASE,"jc_official.json"),encoding="utf-8"))
LT =json.load(open(os.path.join(BASE,"league_tables.json"),encoding="utf-8"))

NUM=re.compile(r"-?\d+(?:\.\d+)?")
def f(x):
    if x is None: return None
    m=NUM.search(str(x))
    return float(m.group()) if m else None
def devig3(o):
    v=[f(x) for x in o]
    if None in v or min(v)<=1.0: return None
    inv=[1.0/x for x in v]; s=sum(inv)
    return [x/s for x in inv] if s>0 else None
LINE_MAP={"平手":0.0,"平手/半球":0.25,"半球":0.5,"半球/一球":0.75,"一球":1.0,"一球/球半":1.25,
          "球半":1.5,"球半/两球":1.75,"两球":2.0,"两球/两球半":2.25,"两球半":2.5,"两球半/三球":2.75,
          "三球":3.0,"三球/三球半":3.25,"三球半":3.5,"三球半/四球":3.75,"四球":4.0,"四球/四球半":4.25,
          "四球半":4.5,"四球半/五球":4.75,"五球":5.0}
def line_num(s):
    if s is None: return None
    s=re.sub(r"\s*(升|降|↑|↓)\s*$","",str(s).strip()).strip()
    if s in LINE_MAP: return LINE_MAP[s]
    if s.startswith("受"):
        v=LINE_MAP.get(s[1:].strip()); return -v if v is not None else None
    return f(s)

# ---------- 第2层 市场 ----------
SHARP={"P*********":3.0,"B*****":2.0,"*冠":2.0,"威***":2.0,"易**":1.5,"伟*":1.5,"*门":1.5,"立*":1.5}
OUTLIER_DEV=0.15
def market_signal(m):
    rows=[]
    for r in (m.get("ouzhi") or []):
        c=r.get("company","")
        if c.startswith("官"): continue
        p=devig3(r.get("live") or [])
        if not p: continue
        rows.append((c,SHARP.get(c,1.0),p,devig3(r.get("open") or [])))
    if not rows: return None
    # 稳健过滤：剔除主客赔率整行颠倒等畸形行。
    # 实测 2641 条公司行中，99% 偏离跨公司中位数 <0.07；偏离 >0.15 的仅 0.15%，全部是整行颠倒。
    if len(rows)>=5:
        med=[sorted(x[2][i] for x in rows)[len(rows)//2] for i in range(3)]
        rows=[x for x in rows if max(abs(x[2][i]-med[i]) for i in range(3))<=OUTLIER_DEV]
    if not rows: return None
    acc=[0.0]*3; ws=0.0; sacc=[0.0]*3; sws=0.0; oacc=[0.0]*3; ows=0.0
    for c,w,p,po in rows:
        for i in range(3): acc[i]+=p[i]*w
        ws+=w
        if w>=2.0:
            for i in range(3): sacc[i]+=p[i]*w
            sws+=w
        if po:
            for i in range(3): oacc[i]+=po[i]*w
            ows+=w
    allp=[x/ws for x in acc]; shp=[x/sws for x in sacc] if sws>0 else allp
    mix=[0.5*allp[i]+0.5*shp[i] for i in range(3)]
    opn=[x/ows for x in oacc] if ows>0 else mix
    return dict(all=allp,sharp=shp,mix=mix,open=opn,n_comp=len(rows))

def book_lines(m,kind):
    out={}
    for r in (m.get(kind) or []):
        lv=r.get("live") or {}; op=r.get("open") or {}
        out[r.get("company","")]=dict(live_line=line_num(lv.get("line")),live_up=f(lv.get("up")),
            live_dn=f(lv.get("down")),open_line=line_num(op.get("line")),open_up=f(op.get("up")),
            open_dn=f(op.get("down")),live_raw=lv.get("line"),open_raw=op.get("line"),
            live_time=r.get("live_time"))
    return out
REP=["*冠","P*********","威***","B*****","*门","立*","易**","伟*"]
def rep_book(d):
    for c in REP:
        if c in d and d[c]["live_line"] is not None: return c,d[c]
    for c,v in d.items():
        if v["live_line"] is not None: return c,v
    return None,None

# ---------- 第3层 Dixon-Coles ----------
RHO=-0.08; MAXG=12
def pois_tab(lam):
    lam=max(lam,0.02); t=[math.exp(-lam)]
    for k in range(1,MAXG+1): t.append(t[-1]*lam/k)
    return t
def dc_matrix(lh,la,rho=RHO):
    ph=pois_tab(lh); pa=pois_tab(la)
    M=[[0.0]*(MAXG+1) for _ in range(MAXG+1)]
    for i in range(MAXG+1):
        for j in range(MAXG+1):
            tau=1.0
            if i==0 and j==0: tau=1.0-lh*la*rho
            elif i==0 and j==1: tau=1.0+lh*rho
            elif i==1 and j==0: tau=1.0+la*rho
            elif i==1 and j==1: tau=1.0-rho
            M[i][j]=max(tau,0.0)*ph[i]*pa[j]
    s=sum(sum(r) for r in M)
    for i in range(MAXG+1):
        for j in range(MAXG+1): M[i][j]/=s
    return M
def probs(M):
    H=D=A=0.0
    for i in range(MAXG+1):
        for j in range(MAXG+1):
            v=M[i][j]
            if i>j: H+=v
            elif i==j: D+=v
            else: A+=v
    return H,D,A
def margin_dist(M):
    """净胜球分布 d = 主-客，索引 0..2*MAXG 对应 d=-MAXG..MAXG"""
    dist=[0.0]*(2*MAXG+1)
    for i in range(MAXG+1):
        for j in range(MAXG+1):
            dist[i-j+MAXG]+=M[i][j]
    return dist

def cover_from_dist(dist,line):
    def single(x):
        k=round(x*2)/2.0
        p=0.0
        for idx,v in enumerate(dist):
            d=idx-MAXG
            if abs(k-round(k))<1e-9:
                if d>k: p+=v
                elif d==k: p+=0.5*v
            else:
                if d>k: p+=v
        return p
    frac=abs(line*2-round(line*2))
    if abs(frac-0.5)<1e-9:
        return 0.5*single(line-0.25)+0.5*single(line+0.25)
    return single(line)

def cover_prob(M,line):
    return cover_from_dist(margin_dist(M),line)

def fit_market(mkt,T0,az=None):
    """az=(line, p_cover_implied)：把亚盘覆盖率一并纳入拟合，锁定净胜球期望"""
    best=None
    for Ti in range(20,116):
        T=Ti*0.05
        for fi in range(10,96):
            fr=fi*0.01; lh=T*fr; la=T*(1-fr)
            if lh<0.10 or la<0.10: continue
            M=dc_matrix(lh,la)
            dist=margin_dist(M)
            H=sum(dist[MAXG+1:]); D=dist[MAXG]; A=sum(dist[:MAXG])
            loss=(H-mkt[0])**2+(D-mkt[1])**2+(A-mkt[2])**2
            if T0 is not None: loss+=0.030*(T-T0)**2
            if az is not None:
                loss+=0.050*(cover_from_dist(dist,az[0])-az[1])**2
            if best is None or loss<best[0]: best=(loss,lh,la)
    return best

# ---------- 第1层 基本面 ----------
LEAGUE_KEY={"欧协联":None,"澳超":"澳超","法国杯":"法甲","德乙":"德乙","意甲":"意甲","荷乙":"荷乙",
            "德甲":"德甲","英冠":"英冠","美职联":"美职联"}
def uecl_ref():
    s=n=0.0
    for r in UE:
        gf=f(r.get("gf")); pl=f(r.get("played"))
        if gf is not None and pl: s+=gf; n+=pl
    return s/n if n else 1.40
UE_REF=uecl_ref()
def league_ref(m):
    lg=m.get("league","")
    if lg=="欧协联": return UE_REF,"欧协联"
    k=LEAGUE_KEY.get(lg)
    if k and k in LT: return LT[k]["avg_goals_per_team"],k
    # 兜底：用双方近期同赛事进球均值
    tot=0.0; cnt=0.0
    for side in ("home","away"):
        for g in get_form(m,side):
            tot+=f(g.get("gf"))+f(g.get("ga_")); cnt+=2
    return (tot/cnt if cnt else 1.40), "form"

def get_form(m,side):
    """近期战绩。**按位置取，不按队名匹配** —— 这是刻意的，不要改成按名字查。

    原因：form 的键是 500.com 页面上的**全名**（贝尔格莱德红星），而 m["home"] 是
    **简称**（贝红星）；客队更常完全不同（阿拉木图 vs 凯拉特、红色小鬼 vs 林肯红魔，
    同一俱乐部的不同译名）。实测 16 场里 4 场客队名对不上、1 场还产生歧义
    （"特"同时出现在特温特与凯拉特）。按名字查反而会取错队。
    页面结构保证主队在前（parse_form 按页面顺序构造 dict），故位置可靠。
    """
    forms=m.get("form") or {}
    ks=list(forms.keys())
    if len(ks)!=2:
        # 正常应恰为 2 个键。数量不对说明页面结构变了，必须暴露出来而不是静默取错队。
        print("  [警告] form 键数量异常（%d 个，期望 2）：%s" % (len(ks), ks))
    if side=="home":
        return forms[ks[0]] if ks else []
    return forms[ks[1]] if len(ks)>1 else []

def find_team_in_table(tbl,name):
    if not tbl: return None
    for t in tbl["teams"]:
        if t["team"]==name: return t
    for t in tbl["teams"]:
        if name in t["team"] or t["team"] in name: return t
    for t in tbl["teams"]:
        if sum(1 for ch in name if ch in t["team"])>=max(2,len(name)-1): return t
    return None

def rows_of(m,side):
    for key in ("standings_league","standings_cup"):
        blk=(m.get(key) or {}).get(side) or {}
        rows=blk.get("rows") or {}
        if rows and "总成绩" in rows: return rows,blk.get("name","")
    return None,None

K_SHRINK=3.0
HOME_BOOST, AWAY_BOOST = 1.10, 0.92
def shrink(rate,n,ref,k=K_SHRINK):
    return (n*rate+k*ref)/(n+k)

def season_rates(m,side,ref):
    """返回 (进攻率, 防守率, 样本说明)
    主客场拆分样本 >=4 场时以拆分为准；2-3 场时降权混合；不足则用总成绩+固定主客系数。
    """
    rows,name=rows_of(m,side)
    if not rows: return None
    def g(lbl,k):
        r=rows.get(lbl) or {}
        return f(r.get(k))
    tot_p,tot_gf,tot_ga=g("总成绩","played"),g("总成绩","gf"),g("总成绩","ga")
    if not tot_p: return None
    ctx="主场" if side=="home" else "客场"
    c_p,c_gf,c_ga=g(ctx,"played"),g(ctx,"gf"),g(ctx,"ga")
    tot_att=shrink(tot_gf/tot_p,tot_p,ref)
    tot_def=shrink(tot_ga/tot_p,tot_p,ref)
    boost_att = HOME_BOOST if side=="home" else AWAY_BOOST
    boost_def = AWAY_BOOST if side=="home" else HOME_BOOST
    base_att=tot_att*boost_att
    base_def=tot_def*boost_def
    if c_p and c_p>=4:
        w=0.5
        s_att=shrink(c_gf/c_p,c_p,ref); s_def=shrink(c_ga/c_p,c_p,ref)
        note=f"{ctx}{int(c_p)}场(拆分权重{w:.0%})"
    elif c_p and c_p>=2:
        w=0.25
        s_att=shrink(c_gf/c_p,c_p,ref); s_def=shrink(c_ga/c_p,c_p,ref)
        note=f"{ctx}{int(c_p)}场(拆分权重{w:.0%},样本小)"
    else:
        w=0.0; s_att=s_def=None
        note="仅总成绩"
    att = w*s_att+(1-w)*base_att if s_att is not None else base_att
    dfn = w*s_def+(1-w)*base_def if s_def is not None else base_def
    return att,dfn,note

def form_rates(m,side,ref,allow):
    lst=get_form(m,side)
    same=[g for g in lst if g.get("comp") in allow]
    if len(same)<5: return None
    n=len(same); gf=sum(f(g["gf"]) for g in same)/n; ga=sum(f(g["ga_"]) for g in same)/n
    return shrink(gf,n,ref,3.0),shrink(ga,n,ref,3.0),f"近{n}场同赛事"

COMP_ALLOW={"欧协联":["欧协联"],"澳超":["澳超"],"法国杯":["法甲","法国杯"],"德乙":["德乙"],"意甲":["意甲"],
            "荷乙":["荷乙"],"德甲":["德甲"],"英冠":["英冠"],"美职联":["美职联","美职"]}
def fundamental(m):
    lg=m.get("league","")
    ref,ref_src=league_ref(m)
    allow=COMP_ALLOW.get(lg,[lg])
    hs=season_rates(m,"home",ref); as_=season_rates(m,"away",ref)
    hf=form_rates(m,"home",ref,allow); af=form_rates(m,"away",ref,allow)
    if not (hs or hf) or not (as_ or af): return None
    def mixrate(s,f,idx):
        if s and f: return 0.7*s[idx]+0.3*f[idx]
        if s: return s[idx]
        if f: return f[idx]
        return None
    h_att=mixrate(hs,hf,0); h_def=mixrate(hs,hf,1)
    a_att=mixrate(as_,af,0); a_def=mixrate(as_,af,1)
    if None in (h_att,h_def,a_att,a_def): return None
    lh=h_att*a_def/ref; la=a_att*h_def/ref
    src=[]
    if hs: src.append(f"赛季[{hs[2]}/{as_[2]}]" if as_ else f"赛季[{hs[2]}]")
    if hf and af: src.append(f"近期[{hf[2]}/{af[2]}]")
    return dict(lh=lh,la=la,ref=ref,ref_src=ref_src,src="+".join(src),
                h_att=h_att,h_def=h_def,a_att=a_att,a_def=a_def)

# ---------- 伤停/轮换/战意 ----------
# 【已废弃 · 必须保持为空】
# 原设计：ADJ[场次编号] = 手工乘数 + why 文本，情报乘数挂在基本面 λ 上。
# 现状：基本面权重恒为 0，这些乘数对概率已无任何影响；
#       而 why 文本曾被直接输出到 model_out.json —— 键是「周四001」这种场次编号，
#       下一轮同样存在「周四001」，会把上一轮的伤停理由套到完全不同的比赛上。
# 现在 why 一律由 intel_items.json 经 intel.describe() 生成，见 model3.py 主流程。
# 不要在这里重新填入任何场次编号。
ADJ = {}
ADJ_DEPRECATED = True
CLAMP_LO,CLAMP_HI=0.60,1.60
# 基本面概率层权重：回测证明有害，恒为 0。
# 依据：固定模型市场层只改权重，Brier 随 w 严格单调上升，最优点 w=0；
#       w=0.35 相对 w=0 的 ΔBrier = -0.00629，95% CI [-0.01193, -0.00079]，不含 0。
# 详见 references/backtest.md。**不要因为"这场基本面很好"就改回非 0。**
# 情报层已从基本面剥离，改由 intel.py 直接作用在市场 λ 上（见 intel.py）。
W_FUND_BASE=0.0

def parse_crs(d):
    out={}
    for k,v in d.items():
        if k.endswith("f"): continue
        if k.startswith("s") and "s" in k[1:]:
            a,b=k[1:].split("s")
            if a.isdigit() and b.isdigit(): out[f"{int(a)}-{int(b)}"]=f(v)
            elif a=="1" and b=="h": out["胜其它"]=f(v)
            elif a=="1" and b=="d": out["平其它"]=f(v)
            elif a=="1" and b=="a": out["负其它"]=f(v)
    return out
def parse_ttg(d):
    return {k[1:]:f(v) for k,v in d.items() if k.startswith("s") and k[1:].isdigit() and not k.endswith("f")}

# ---------- 主流程 ----------
# 情报说明文本：来自 intel_items.json，经 intel.describe() 生成。
# 不再使用已废弃的 ADJ 表（见上方说明）—— 那张表以场次编号为键，
# 下一轮会与本轮编号撞车，把上一轮的伤停理由套到不同的比赛上。
try:
    import intel as _intel
    _ITEMS_RAW = json.load(open(os.path.join(BASE, "intel_items.json"), encoding="utf-8"))
    _ITEMS = {}
    # intel_items.json 结构：[{no, fid, date, league, home, away, items:[{team,type,note}...]}]
    for _r in (_ITEMS_RAW if isinstance(_ITEMS_RAW, list) else []):
        _ITEMS[_r.get("no")] = _r.get("items") or []
    def why_of(no):
        its = _ITEMS.get(no) or []
        if not its:
            return "无情报条目（模型即纯市场层）"
        return _intel.describe(its)
except Exception as _e:
    print("  [警告] 未能加载 intel_items.json，why 字段将留空：%s" % _e)
    def why_of(no):
        return ""

results=[]
for fid,m in MD.items():
    no=m.get("no"); hn=m.get("home"); an=m.get("away"); lg=m.get("league")
    jc=JCO.get(no)
    ms=market_signal(m)
    if not ms: continue
    az=book_lines(m,"yazhi"); tt=book_lines(m,"daxiao")
    azc,azv=rep_book(az); ttc,ttv=rep_book(tt)
    tot_line=ttv["live_line"] if ttv else None
    tot_up=ttv["live_up"] if ttv else None
    T0=tot_line+max(-0.6,min(0.9,(0.85-tot_up)*1.6)) if (tot_line is not None and tot_up is not None) else None
    az_fit=None
    if azv and azv["live_line"] is not None and azv["live_up"]:
        w=azv["live_up"]
        if w>0: az_fit=(azv["live_line"], 1.0/(1.0+w))
    loss,lh_m,la_m=fit_market(ms["mix"],T0,az_fit)
    fu=fundamental(m); adj=ADJ.get(no,dict(h=1.0,a=1.0,why=""))
    w_f=W_FUND_BASE; clamp_flag=False; dev_flag=False; dev=None
    if fu:
        lh_f=fu["lh"]*adj["h"]; la_f=fu["la"]*adj["a"]
        dev=abs((lh_f+la_f)-(lh_m+la_m))/(lh_m+la_m)
        if dev>0.25:
            dev_flag=True; w_f*=0.5
        lo_h,hi_h=lh_m*CLAMP_LO,lh_m*CLAMP_HI
        lo_a,hi_a=la_m*CLAMP_LO,la_m*CLAMP_HI
        if lh_f<lo_h or lh_f>hi_h or la_f<lo_a or la_f>hi_a:
            clamp_flag=True
            lh_f=min(max(lh_f,lo_h),hi_h); la_f=min(max(la_f,lo_a),hi_a)
    else:
        lh_f,la_f=lh_m,la_m; w_f=0.0
    w_m=1.0-w_f
    lh=w_m*lh_m+w_f*lh_f; la=w_m*la_m+w_f*la_f
    M=dc_matrix(lh,la); H,D,A=probs(M)

    flat=sorted([(M[i][j],f"{i}-{j}") for i in range(0,8) for j in range(0,8)],reverse=True)
    top=flat[:8]
    pick=max(range(3),key=lambda i:[H,D,A][i]); names=["主胜","平","客胜"]
    def in_dir(s,pk):
        a,b=s.split("-"); a=int(a); b=int(b)
        return (a>b) if pk==0 else ((a==b) if pk==1 else (a<b))
    dir_scores=[(p,s) for p,s in flat if in_dir(s,pick)][:4]
    best_overall=flat[0]
    contra = not in_dir(best_overall[1],pick)

    had=jc["had"] if jc else {}; hhad=jc["hhad"] if jc else {}
    has_had=bool(jc and jc.get("has_had"))
    crs_odds=parse_crs(jc["crs"]) if jc else {}
    ttg_odds=parse_ttg(jc["ttg"]) if jc else {}
    jc_implied=devig3([had.get("h"),had.get("d"),had.get("a")]) if has_had else None
    gl=f(hhad.get("goalLine")) if hhad.get("goalLine") not in (None,"") else None
    rq=rq_ev=None
    if gl is not None:
        gl=int(gl); rH=rD=rA=0.0
        for i in range(MAXG+1):
            for j in range(MAXG+1):
                d=i+gl-j
                if d>0: rH+=M[i][j]
                elif d==0: rD+=M[i][j]
                else: rA+=M[i][j]
        rq=(rH,rD,rA)
        o=[f(hhad.get("h")),f(hhad.get("d")),f(hhad.get("a"))]
        if None not in o: rq_ev=[rH*o[0]-1,rD*o[1]-1,rA*o[2]-1]
    ev=None
    if has_had:
        o=[f(had.get("h")),f(had.get("d")),f(had.get("a"))]
        if None not in o: ev=[H*o[0]-1,D*o[1]-1,A*o[2]-1]
    ttg_p={str(k):sum(M[i][j] for i in range(MAXG+1) for j in range(MAXG+1) if i+j==k) for k in range(0,7)}
    ttg_p["7"]=sum(M[i][j] for i in range(MAXG+1) for j in range(MAXG+1) if i+j>=7)
    # 大小球两个口径，必须分开，不可混用：
    #   over_p      = P(总进球 > 盘口)         无条件，**用于算 EV**（走水退本金，必须计入）
    #   over_p_cond = P(总进球 > 盘口 | ≠盘口) 条件，**用于比命中率 / 判方向**（走水不参与比较）
    # 整球盘口（2.0/3.0/4.0）有走水，两者差别可达 10pt 以上；半球盘口两者相等。
    # 审计实测：拿 over_p 去比「排除走水后的实际大球率」会得出 −16.79pt 的假偏差，
    #          换算成同口径后只有 −0.64pt。
    over_p=over_p_cond=push_p=None
    if tot_line is not None:
        over_p=sum(M[i][j] for i in range(MAXG+1) for j in range(MAXG+1) if i+j>tot_line)
        push_p=sum(M[i][j] for i in range(MAXG+1) for j in range(MAXG+1) if i+j==tot_line)
        under_p=sum(M[i][j] for i in range(MAXG+1) for j in range(MAXG+1) if i+j<tot_line)
        denom=over_p+under_p
        over_p_cond=over_p/denom if denom>0 else None
    score_ev=[(s,p,crs_odds[s],p*crs_odds[s]-1) for p,s in flat[:8] if crs_odds.get(s)]
    az_move=None
    if azv and azv["open_line"] is not None and azv["live_line"] is not None:
        d=azv["live_line"]-azv["open_line"]
        az_move="升盘" if d>0 else ("降盘" if d<0 else "稳盘")
    diff=abs([H,D,A][pick]-[ms["mix"][0],ms["mix"][1],ms["mix"][2]][pick])
    second=sorted(range(3),key=lambda i:-[H,D,A][i])[1]
    gap=[H,D,A][pick]-[H,D,A][second]
    results.append(dict(
        no=no,league=lg,kickoff=(jc["date"][5:]+" "+jc["time"][:5]) if jc else m.get("kickoff_bj"),
        home=hn,away=an,home_rank=m.get("home_rank"),away_rank=m.get("away_rank"),
        mkt=ms["mix"],mkt_open=ms["open"],jc_implied=jc_implied,has_had=has_had,
        had_odds=[f(had.get("h")),f(had.get("d")),f(had.get("a"))] if has_had else None,
        hhad_odds=[f(hhad.get("h")),f(hhad.get("d")),f(hhad.get("a"))],goal_line=gl,
        rq_prob=rq,rq_ev=rq_ev,
        lh_m=lh_m,la_m=la_m,lh_f=lh_f,la_f=la_f,lh=lh,la=la,w_f=w_f,clamp=clamp_flag,
        dev=dev,dev_flag=dev_flag,fu=fu,
        H=H,D=D,A=A,top=top,dir_scores=dir_scores,best_overall=best_overall,contra=contra,
        score_ev=score_ev,crs_odds=crs_odds,ttg_p=ttg_p,ttg_odds=ttg_odds,
        tot_line=tot_line,over_p=over_p,over_p_cond=over_p_cond,push_p=push_p,
        tot_raw=ttv["live_raw"] if ttv else None,
        tot_open_raw=ttv["open_raw"] if ttv else None,tot_up=tot_up,tot_dn=ttv["live_dn"] if ttv else None,
        az_raw=azv["live_raw"] if azv else None,az_open_raw=azv["open_raw"] if azv else None,
        az_move=az_move,az_up=azv["live_up"] if azv else None,az_dn=azv["live_dn"] if azv else None,
        az_book=azc,tot_book=ttc,ev=ev,pick=pick,pick_name=names[pick],diff=diff,
        second_name=names[second],gap=gap,why=why_of(no),fit_loss=loss,
        jc_time=(had.get("updateTime") if has_had else hhad.get("updateTime")),
    ))

order=["周四001","周四002","周四003","周四004","周四005","周四006","周四007","周四008",
       "周五001","周五002","周五003","周五004","周五005","周五006","周五007","周五008"]
results.sort(key=lambda r:order.index(r["no"]))
json.dump(results,open(os.path.join(BASE,"model_out.json"),"w",encoding="utf-8"),
          ensure_ascii=False,indent=1,default=str)

P=lambda x:f"{x*100:.1f}%"
print("联赛场均进球基准(每队每场):", {k:round(v['avg_goals_per_team'],3) for k,v in LT.items()},
      "| 欧协联:",round(UE_REF,3))
print("="*118)
for r in results:
    fu=r["fu"]
    print(f"\n【{r['no']}】{r['league']}  {r['kickoff']}  {r['home']}[{r['home_rank']}] vs {r['away']}[{r['away_rank']}]")
    print(f"  市场(去水) 主{P(r['mkt'][0])} 平{P(r['mkt'][1])} 客{P(r['mkt'][2])}   开盘 主{P(r['mkt_open'][0])} 平{P(r['mkt_open'][1])} 客{P(r['mkt_open'][2])}")
    if r["has_had"]:
        o=r["had_odds"]; e=r["ev"]
        print(f"  竞彩胜平负 {o[0]:.2f}/{o[1]:.2f}/{o[2]:.2f}({r['jc_time']}) 官方隐含 主{P(r['jc_implied'][0])} 平{P(r['jc_implied'][1])} 客{P(r['jc_implied'][2])}"
              f"  EV {e[0]*100:+.1f}%/{e[1]*100:+.1f}%/{e[2]*100:+.1f}%")
    else:
        print("  竞彩胜平负 —— 未开售（仅让球胜平负）——")
    if r["goal_line"] is not None and r["rq_prob"]:
        o=r["hhad_odds"]; e=r["rq_ev"]
        s=f"  竞彩让球({r['goal_line']:+d}) {o[0]:.2f}/{o[1]:.2f}/{o[2]:.2f}  模型让球 主{P(r['rq_prob'][0])} 平{P(r['rq_prob'][1])} 客{P(r['rq_prob'][2])}"
        if e: s+=f"  EV {e[0]*100:+.1f}%/{e[1]*100:+.1f}%/{e[2]*100:+.1f}%"
        print(s)
    src=fu["src"] if fu else "无"
    print(f"  λ 市场({r['lh_m']:.2f},{r['la_m']:.2f}) 基本面({r['lh_f']:.2f},{r['la_f']:.2f})[权重{r['w_f']:.2f}"
          f"{' 限幅' if r['clamp'] else ''}{' 总进球背离' if r['dev_flag'] else ''}] 融合({r['lh']:.2f},{r['la']:.2f}) 期望总进球={r['lh']+r['la']:.2f}")
    print(f"    基本面来源: {src}  基准={fu['ref']:.3f}({fu['ref_src']})" if fu else "    基本面来源: 无")
    print(f"  模型 主{P(r['H'])} 平{P(r['D'])} 客{P(r['A'])}  → {r['pick_name']}（与市场差{r['diff']*100:.1f}pt，领先次选{r['gap']*100:.1f}pt）")
    print(f"  亚盘 {r['az_raw']}(初{r['az_open_raw']},{r['az_move']}) {r['az_up']}/{r['az_dn']}[{r['az_book']}]  "
          f"大小 {r['tot_raw']}(初{r['tot_open_raw']}) {r['tot_up']}/{r['tot_dn']}[{r['tot_book']}]"
          + (f" P(大{r['tot_line']})={P(r['over_p'])}"
             + (f" 走水{P(r['push_p'])} 条件{P(r['over_p_cond'])}" if r.get("push_p") and r["push_p"] > 0.005 else "")
             if r['over_p'] is not None else ""))
    print("  方向内比分: "+"  ".join(f"{s}({p*100:.1f}%)" for p,s in r["dir_scores"][:3])
          + (f"   ⚠全场最高单点={r['best_overall'][1]}({r['best_overall'][0]*100:.1f}%)与方向相反" if r["contra"] else ""))
    if r["score_ev"]:
        print("  比分EV: "+"  ".join(f"{s}@{o:.1f}={e*100:+.0f}%" for s,p,o,e in r["score_ev"][:4]))
    print("  总进球: "+"  ".join(f"{k}球{P(v)}" for k,v in r["ttg_p"].items() if v>0.03))
    print(f"  调整: {r['why']}")
print("\n-> model_out.json")
