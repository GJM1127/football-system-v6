# -*- coding: utf-8 -*-
import json, os, sys, math, random, statistics
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
sys.stdout.reconfigure(encoding="utf-8")
from model3_head import dc_matrix, probs
recs=json.load(open("backtest_raw.json",encoding="utf-8"))

print("="*78); print("一、全样本基本面权重扫描"); print("="*78)
ok=[]
for r in recs:
    w=r.get("wf2") or 0.0
    if not r.get("fu_all") or w<=0: continue
    lh_f=(r["lh2"]-(1-w)*r["lh_m"])/w; la_f=(r["la2"]-(1-w)*r["la_m"])/w
    if not (0.05<lh_f<6 and 0.05<la_f<6): continue
    r=dict(r); r["lh_f"]=lh_f; r["la_f"]=la_f; ok.append(r)
print("基本面可用：%d / %d 场" % (len(ok),len(recs)))
def sc(ps):
    b=ll=0.0; hit=0
    for r,p in zip(ok,ps):
        y=r["y"]; b+=sum((p[k]-y[k])**2 for k in range(3))
        ll-=sum(y[k]*math.log(max(p[k],1e-9)) for k in range(3))
        if p.index(max(p))==y.index(1): hit+=1
    n=len(ok); return hit/n*100,b/n,ll/n
pm=[probs(dc_matrix(r["lh_m"],r["la_m"])) for r in ok]
pf=[probs(dc_matrix(r["lh_f"],r["la_f"])) for r in ok]
a,b,l=sc([r["p0"] for r in ok]); print("  V0 市场去水      命中 %5.2f%%  Brier %.4f  LogLoss %.4f"%(a,b,l))
a,b,l=sc(pf);                      print("  纯基本面 w=1     命中 %5.2f%%  Brier %.4f  LogLoss %.4f"%(a,b,l))
print()
print("%-5s | %-8s %-8s %-8s | %-8s %-8s %-8s"%("w","λ混合命中","Brier","LogLoss","概率混合命中","Brier","LogLoss"))
base=None; rows=[]
for w in [0.0,0.05,0.10,0.15,0.20,0.25,0.30,0.35,0.40,0.50]:
    A=[];B=[]
    for r,p_m,p_f in zip(ok,pm,pf):
        A.append(probs(dc_matrix((1-w)*r["lh_m"]+w*r["lh_f"],(1-w)*r["la_m"]+w*r["la_f"])))
        B.append([(1-w)*p_m[k]+w*p_f[k] for k in range(3)])
    a1,b1,l1=sc(A); a2,b2,l2=sc(B); rows.append((w,b1,b2))
    if w==0.0: base=b1
    print("%-5.2f | %-8.2f %-8.4f %-8.4f | %-8.2f %-8.4f %-8.4f"%(w,a1,b1,l1,a2,b2,l2))
print()
# 配对检验 w=0.35 vs w=0
d=[]
for r in zip(ok,pm,pf):
    rr,p_m,p_f=r
    p35=probs(dc_matrix(0.65*rr["lh_m"]+0.35*rr["lh_f"],0.65*rr["la_m"]+0.35*rr["la_f"]))
    d.append(sum((p_m[k]-rr["y"][k])**2 for k in range(3))-sum((p35[k]-rr["y"][k])**2 for k in range(3)))
m=statistics.mean(d); random.seed(7)
bs=sorted(sum(random.choices(d,k=len(d)))/len(d) for _ in range(4000))
lo,hi=bs[100],bs[3900]
print("w=0.35 相对 w=0 的 ΔBrier %+.5f  95%%CI [%+.5f, %+.5f]  %s"%(m,lo,hi,"显著" if (lo>0 or hi<0) else "不显著"))

print(); print("="*78); print("二、竞彩让球方向校准（全样本）"); print("="*78)
rq=[r for r in recs if r.get("rq") is not None and r.get("rq_p")]
n=len(rq); print("有让球线：%d 场"%n)
def rqy(r):
    y=r["rq_y"]
    return y if isinstance(y,list) else [1 if y==i else 0 for i in range(3)]
exp=sum(max(r["rq_p"]) for r in rq)/n
hit=sum(1 for r in rq if r["rq_p"].index(max(r["rq_p"]))==rqy(r).index(1))/n
print("模型期望命中 %.2f%%   实际命中 %.2f%%   差 %+.2fpt"%(exp*100,hit*100,(hit-exp)*100))
se=math.sqrt(hit*(1-hit)/n); print("实际命中 95%% 区间 [%.2f%%, %.2f%%]"%((hit-1.96*se)*100,(hit+1.96*se)*100))
print()
from collections import defaultdict
g=defaultdict(list)
for r in rq: g[r["rq"]].append(r)
print("按让球线分组：")
for k in sorted(g):
    v=g[k]; e=sum(max(r["rq_p"]) for r in v)/len(v)
    h=sum(1 for r in v if r["rq_p"].index(max(r["rq_p"]))==rqy(r).index(1))/len(v)
    print("  让球 %+d：%3d 场  期望 %5.2f%%  实际 %5.2f%%  差 %+6.2fpt"%(k,len(v),e*100,h*100,(h-e)*100))
print()
print("按让球结果拆分：")
for i,nm in enumerate(["让球主胜","让球平","让球客胜"]):
    mp=sum(r["rq_p"][i] for r in rq)/n; ap=sum(1 for r in rq if rqy(r)[i]==1)/n
    print("  %-6s 模型 %5.2f%%  实际 %5.2f%%  差 %+6.2fpt"%(nm,mp*100,ap*100,(ap-mp)*100))

print(); print("="*78); print("三、总进球：盘口 vs 模型 vs 实际"); print("="*78)
tl=[r for r in recs if r.get("tot_line") is not None]
print("有大小球盘口：%d 场"%len(tl))
print("盘口均值 %.3f   模型拟合 %.3f   实际 %.3f"%(
    statistics.mean(r["tot_line"] for r in tl),
    statistics.mean(r["lh_m"]+r["la_m"] for r in tl),
    statistics.mean(r["gh"]+r["ga"] for r in tl)))
d=[r["gh"]+r["ga"]-r["tot_line"] for r in tl]
m=statistics.mean(d); sd=statistics.stdev(d); se2=sd/math.sqrt(len(d))
print("实际-盘口 均值 %+.3f  标准误 %.3f  t=%.2f"%(m,se2,m/se2))
ov=sum(1 for r in tl if r["gh"]+r["ga"]>r["tot_line"])
pu=sum(1 for r in tl if r["gh"]+r["ga"]==r["tot_line"])
un=sum(1 for r in tl if r["gh"]+r["ga"]<r["tot_line"])
print("大球 %d / 走水 %d / 小球 %d   大球占比 %.2f%%"%(ov,pu,un,ov/(ov+un)*100))
print("z=%.2f（|z|>1.96 才显著）"%((ov/(ov+un)-0.5)/math.sqrt(0.25/(ov+un))))
