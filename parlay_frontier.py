# -*- coding: utf-8 -*-
"""二串一的 概率—赔率 前沿：按赔率分档，看每档的概率与期望盈亏"""
import json, os, sys, itertools
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
sys.stdout.reconfigure(encoding="utf-8")
import intel
from parlay import load_round, NAMES

legs=load_round()
combos=[]
for a,b in itertools.combinations(legs,2):
    ia,ib=NAMES.index(a["pick"]),NAMES.index(b["pick"])
    pc=a["p"][ia]*b["p"][ib]; oc=a["odds"][ia]*b["odds"][ib]
    combos.append(dict(a=a,b=b,pc=pc,oc=oc,ev=pc*oc-1))

print("全部二串一组合：%d 种" % len(combos))
print()
bands=[(1.5,2.0),(2.0,2.5),(2.5,3.0),(3.0,4.0),(4.0,99)]
print("="*96)
print("按串关赔率分档")
print("="*96)
print("%-12s %-7s %-12s %-12s %-12s %-10s"%("赔率区间","组合数","平均概率","平均赔率","平均EV","最好EV"))
print("-"*96)
for lo,hi in bands:
    sub=[c for c in combos if lo<=c["oc"]<hi]
    if not sub: continue
    print("%-12s %-7d %-12s %-12.2f %-12s %-10s"%(
        "%.1f-%.1f"%(lo,hi) if hi<99 else "%.1f以上"%lo,
        len(sub),
        "%.1f%%"%(sum(c["pc"] for c in sub)/len(sub)*100),
        sum(c["oc"] for c in sub)/len(sub),
        "%+.1f%%"%(sum(c["ev"] for c in sub)/len(sub)*100),
        "%+.1f%%"%(max(c["ev"] for c in sub)*100)))
print()
print("="*96)
print("三档推荐（概率换赔率的代价一目了然）")
print("="*96)
def show(c,tag):
    a,b=c["a"],c["b"]
    ia,ib=NAMES.index(a["pick"]),NAMES.index(b["pick"])
    print("%s" % tag)
    print("  %s %s @%.2f (%.1f%%)  +  %s %s @%.2f (%.1f%%)"%(
        a["no"],a["pick"],a["odds"][ia],a["p"][ia]*100,
        b["no"],b["pick"],b["odds"][ib],b["p"][ib]*100))
    print("  组合概率 %.1f%%   串关赔率 %.2f   100元返 %.0f元   期望盈亏 %+.1f%%"%(
        c["pc"]*100,c["oc"],c["oc"]*100,c["ev"]*100))
    print()
hi_p=max(combos,key=lambda c:c["pc"])
mid=[c for c in combos if 2.6<=c["oc"]<3.4]
mid_p=max(mid,key=lambda c:c["pc"]) if mid else None
hi_o=max(combos,key=lambda c:c["oc"])
show(hi_p,"【最稳】概率最高")
if mid_p: show(mid_p,"【均衡】赔率 2.6-3.4 里概率最高的")
show(hi_o,"【搏冷】赔率最高")
print("="*96)
print("各档里 EV 最优的组合（亏得最少的）")
print("="*96)
for lo,hi in bands:
    sub=[c for c in combos if lo<=c["oc"]<hi]
    if not sub: continue
    c=max(sub,key=lambda x:x["ev"]); a,b=c["a"],c["b"]
    ia,ib=NAMES.index(a["pick"]),NAMES.index(b["pick"])
    print("  赔率 %-8s %s %s@%.2f + %s %s@%.2f  概率 %.1f%%  赔率 %.2f  EV %+.1f%%"%(
        "%.1f-%.1f"%(lo,hi) if hi<99 else "%.1f+"%lo,
        a["no"],a["pick"],a["odds"][ia],b["no"],b["pick"],b["odds"][ib],
        c["pc"]*100,c["oc"],c["ev"]*100))
