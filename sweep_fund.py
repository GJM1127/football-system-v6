# -*- coding: utf-8 -*-
"""基本面层权重扫描：λ 混合 vs 概率混合（基本面 λ 由 lh2/la2/wf2 反解）"""
import json, os, sys, math
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
src=open(os.path.join(HERE,"model3.py"),encoding="utf-8").read()
NS={"__file__":os.path.join(HERE,"model3.py"),"__name__":"h"}
exec(compile(src[:src.index("# ---------- 主流程 ----------")],"h","exec"),NS)
dc_matrix=NS["dc_matrix"]
W_FUND_BACKTEST=0.35   # 与 backtest.py 的 V2/V3 历史权重保持一致
recs=json.load(open("backtest_raw.json",encoding="utf-8"))

def probs(lh,la):
    M=dc_matrix(lh,la)
    h=d=0.0
    for i in range(len(M)):
        for j in range(len(M[i])):
            if i>j: h+=M[i][j]
            elif i==j: d+=M[i][j]
    return [h,d,max(0.0,1.0-h-d)]

ok=[]
for r in recs:
    w=r.get("wf2") or 0.0
    if not r.get("fu_all") or w<=0: continue
    lh_f=(r["lh2"]-(1-w)*r["lh_m"])/w
    la_f=(r["la2"]-(1-w)*r["la_m"])/w
    if not (0.05<lh_f<6 and 0.05<la_f<6): continue
    r=dict(r); r["lh_f"]=lh_f; r["la_f"]=la_f
    ok.append(r)
print("基本面层可用场次：%d / %d" % (len(ok), len(recs)))
if not ok:
    # 常见原因：backtest_raw.json 是用生产权重（基本面归零）跑出来的，wf2 全为 0。
    # 解决：先跑一次 backtest.py —— 它对 V2/V3 固定使用历史权重 0.35。
    print()
    print("  !! 无可用样本。wf2 全为 0 说明 backtest_raw.json 是用基本面权重 0 生成的。")
    print("     解决：python backtest.py   （V2/V3 固定用历史权重 0.35，不跟随生产权重）")
    sys.exit(1)
print()

def score(ps):
    b=ll=0.0; hit=0
    for r,p in zip(ok,ps):
        y=r["y"]
        b+=sum((p[k]-y[k])**2 for k in range(3))
        ll-=sum(y[k]*math.log(max(p[k],1e-9)) for k in range(3))
        if p.index(max(p))==y.index(1): hit+=1
    n=len(ok)
    return hit/n*100, b/n, ll/n

pm=[probs(r["lh_m"],r["la_m"]) for r in ok]
pf=[probs(r["lh_f"],r["la_f"]) for r in ok]
p0=[r["p0"] for r in ok]
print("参考基线（同一批 %d 场）" % len(ok))
for name,ps in [("V0 市场去水",p0),("V1 模型市场层",pm),("纯基本面 w=1",pf)]:
    a,b,l=score(ps); print("  %-14s 命中 %5.2f%%  Brier %.4f  LogLoss %.4f" % (name,a,b,l))
print()
print("%-5s | %-27s | %-27s" % ("w","λ 混合（当前做法）","概率混合"))
print("%-5s | %-8s %-8s %-8s | %-8s %-8s %-8s" % ("","命中%","Brier","LogLoss","命中%","Brier","LogLoss"))
best=[]
for w in [0.0,0.05,0.10,0.15,0.20,0.25,0.30,0.35,0.40,0.50,0.60,0.80]:
    A=[];B=[]
    for r,p_m,p_f in zip(ok,pm,pf):
        A.append(probs((1-w)*r["lh_m"]+w*r["lh_f"], (1-w)*r["la_m"]+w*r["la_f"]))
        B.append([(1-w)*p_m[k]+w*p_f[k] for k in range(3)])
    a1,b1,l1=score(A); a2,b2,l2=score(B)
    best.append((b1,w,"λ")); best.append((b2,w,"概率"))
    print("%-5.2f | %-8.2f %-8.4f %-8.4f | %-8.2f %-8.4f %-8.4f" % (w,a1,b1,l1,a2,b2,l2))
best.sort()
print()
print("Brier 最优：w=%.2f（%s 混合） Brier=%.4f" % (best[0][1],best[0][2],best[0][0]))
print("回测 V2/V3 使用的历史权重：w=%.2f（λ 混合）" % W_FUND_BACKTEST)
print("生产权重（model3.py / model3_head.py 的 W_FUND_BASE）：%.2f" % NS["W_FUND_BASE"])
