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
# 基本面概率层权重：回测证明有害，恒为 0（与 model3.py 保持一致）。
# 依据：w=0.35 相对 w=0 的 ΔBrier = -0.00629，95% CI [-0.01193, -0.00079]，不含 0。
# 详见 references/backtest.md。**不要因为这场基本面很好就改回非 0。**
# 情报层已从基本面剥离，改由 intel.py 直接作用在市场 λ 上。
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

