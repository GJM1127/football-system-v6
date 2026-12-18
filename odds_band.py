# -*- coding: utf-8 -*-
"""547 场：竞彩官方赔率的抽水是否随热门赔率变化？按赔率档看实际盈亏"""
import json, os, sys, statistics
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
sys.stdout.reconfigure(encoding="utf-8")
recs=json.load(open("backtest_raw.json",encoding="utf-8"))
ok=[r for r in recs if r.get("bo") and min(r["bo"])>1.0]
print("有竞彩官方赔率：%d 场" % len(ok))
print()
print("="*92)
print("一、竞彩抽水（过水）是否随热门赔率变化")
print("="*92)
print("%-14s %-8s %-12s %-12s %-10s"%("热门赔率区间","场次","平均过水","平均返奖率","平均热门概率"))
print("-"*92)
bands=[(1.0,1.35),(1.35,1.55),(1.55,1.80),(1.80,2.20),(2.20,99)]
for lo,hi in bands:
    sub=[r for r in ok if lo<=min(r["bo"])<hi]
    if not sub: continue
    ov=statistics.mean(sum(1.0/x for x in r["bo"]) for r in sub)
    fp=statistics.mean(1.0/min(r["bo"]) for r in sub)
    lab="%.2f-%.2f"%(lo,hi) if hi<99 else "%.2f以上"%lo
    print("%-14s %-8d %-12.3f %-12s %-10s"%(lab,len(sub),ov,"%.1f%%"%(100/ov),"%.1f%%"%(fp/ov*100)))
print()
print("="*92)
print("二、按赔率档打热门（竞彩官方赔率）的实际盈亏")
print("="*92)
print("%-14s %-8s %-10s %-12s %-12s"%("热门赔率区间","场次","命中","命中率","ROI"))
print("-"*92)
tot_n=tot_hit=0; tot_pl=0.0
for lo,hi in bands:
    sub=[r for r in ok if lo<=min(r["bo"])<hi]
    if not sub: continue
    hit=0; pl=0.0
    for r in sub:
        i=r["bo"].index(min(r["bo"]))
        if r["y"][i]==1: hit+=1; pl+=r["bo"][i]-1
        else: pl-=1.0
    lab="%.2f-%.2f"%(lo,hi) if hi<99 else "%.2f以上"%lo
    print("%-14s %-8d %-10d %-12s %-12s"%(lab,len(sub),hit,"%.1f%%"%(hit/len(sub)*100),"%+.1f%%"%(pl/len(sub)*100)))
    tot_n+=len(sub); tot_hit+=hit; tot_pl+=pl
print("-"*92)
print("%-14s %-8d %-10d %-12s %-12s"%("合计",tot_n,tot_hit,"%.1f%%"%(tot_hit/tot_n*100),"%+.1f%%"%(tot_pl/tot_n*100)))
print()
print("="*92)
print("三、同样按赔率档，但打模型最大概率方向（而非赔率最低方向）")
print("="*92)
print("%-14s %-8s %-10s %-12s %-12s"%("该方向赔率区间","场次","命中","命中率","ROI"))
print("-"*92)
for lo,hi in bands:
    sub=[]
    for r in ok:
        i=r["p1"].index(max(r["p1"]))
        if lo<=r["bo"][i]<hi: sub.append((r,i))
    if not sub: continue
    hit=0; pl=0.0
    for r,i in sub:
        if r["y"][i]==1: hit+=1; pl+=r["bo"][i]-1
        else: pl-=1.0
    lab="%.2f-%.2f"%(lo,hi) if hi<99 else "%.2f以上"%lo
    print("%-14s %-8d %-10d %-12s %-12s"%(lab,len(sub),hit,"%.1f%%"%(hit/len(sub)*100),"%+.1f%%"%(pl/len(sub)*100)))
