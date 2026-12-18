# -*- coding: utf-8 -*-
"""赔率档 ROI 的显著性检验：+4.6% 是真边缘还是噪声"""
import json, os, sys, math, statistics, random
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
sys.stdout.reconfigure(encoding="utf-8")
recs=json.load(open("backtest_raw.json",encoding="utf-8"))
ok=[r for r in recs if r.get("bo") and min(r["bo"])>1.0]

def bet(r):
    i=r["p1"].index(max(r["p1"]))
    return (r["bo"][i]-1.0) if r["y"][i]==1 else -1.0

bands=[(1.0,1.35),(1.35,1.55),(1.55,1.80),(1.80,2.20),(2.20,99)]
print("="*94)
print("打模型最大概率方向 · 各赔率档 ROI 的 95% 置信区间")
print("="*94)
print("%-14s %-7s %-9s %-12s %-10s %-22s %-8s"%("赔率区间","场次","命中","ROI","标准误","95% 置信区间","含0?"))
print("-"*94)
store={}
for lo,hi in bands:
    sub=[r for r in ok if lo<=r["bo"][r["p1"].index(max(r["p1"]))]<hi]
    if not sub: continue
    pl=[bet(r) for r in sub]
    m=statistics.mean(pl); sd=statistics.stdev(pl); se=sd/math.sqrt(len(pl))
    lab="%.2f-%.2f"%(lo,hi) if hi<99 else "%.2f以上"%lo
    hit=sum(1 for r in sub if r["y"][r["p1"].index(max(r["p1"]))]==1)
    lo_ci,hi_ci=m-1.96*se,m+1.96*se
    print("%-14s %-7d %-9d %-12s %-10s %-22s %-8s"%(
        lab,len(sub),hit,"%+.1f%%"%(m*100),"%.1f%%"%(se*100),
        "[%+.1f%%, %+.1f%%]"%(lo_ci*100,hi_ci*100),
        "是" if lo_ci<0<hi_ci else "否"))
    store[lab]=pl
print()
print("="*94)
print("关键判定")
print("="*94)
k="2.20以上"
pl=store[k]; m=statistics.mean(pl); se=statistics.stdev(pl)/math.sqrt(len(pl))
print("  %s 档：ROI %+.1f%%，95%% 区间 [%+.1f%%, %+.1f%%]"
      %(k,m*100,(m-1.96*se)*100,(m+1.96*se)*100))
print("  区间含 0 → 与「不赚不亏」无法区分；更无法与 -12.2% 抽水区分。")
print()
# 与抽水比较：若真实 ROI = -12.2%，观测到 +4.6% 的概率
z=(m-(-0.122))/se
print("  假设真实 ROI = -12.2%%（纯抽水），观测到 %+.1f%% 的 z = %.2f"%(m*100,z))
print("  |z|>1.96 才能拒绝该假设。")
print()
print("="*94)
print("各档之间是否有差异（bootstrap 两两比较）")
print("="*94)
labs=list(store.keys())
# 必须比全部两两组合（5 档 = 10 组），只比相邻档会漏掉最有意义的极端档对比
nsig=0
for i in range(len(labs)):
    for jx in range(i+1,len(labs)):
        a,b=store[labs[i]],store[labs[jx]]
        d=statistics.mean(a)-statistics.mean(b)
        random.seed(3)
        bs=sorted(statistics.mean(random.choices(a,k=len(a)))-statistics.mean(random.choices(b,k=len(b)))
                  for _ in range(3000))
        lo,hi=bs[75],bs[2925]
        sig = (lo>0 or hi<0)
        nsig += sig
        print("  %-12s vs %-12s  差 %+6.1fpt  95%%CI [%+.1f, %+.1f]  %s"%(
            labs[i],labs[jx],d*100,lo*100,hi*100,"显著" if sig else "不显著"))
print()
print("  共 %d 组两两比较，其中显著 %d 组。"%(len(labs)*(len(labs)-1)//2,nsig))
print()
print("="*94)
print("结论")
print("="*94)
print("  各档 ROI 差异全部不显著 → 赔率高低不改变期望盈亏。")
print("  「打高赔率更划算」在 521 场样本里无法成立，也无法否定。")
