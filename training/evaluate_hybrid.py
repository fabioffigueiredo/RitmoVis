#!/usr/bin/env python3
"""Joint grid: VHM val sequences (aligned) + Pexels real videos manual GT.
Test held-out: VHM test sequences. Pexels GT from contact-sheet manual count."""
import json, itertools, glob
from pathlib import Path
import numpy as np, pandas as pd, sys
sys.path.insert(0,str(Path(__file__).parent))
from train_phase_count import features, count_state_machine
ROOT=Path(__file__).resolve().parents[1]
frames=pd.read_csv(ROOT/"data/raw/vhm/frames.csv")
sq=frames[frames.exercise=="Squat"].sort_values(["clip_id","frame_index"]).reset_index(drop=True)
sq["knee"]=features(sq)["knee_mean_roll3"].values
clips={}
for c,g in sq.groupby("clip_id",sort=False):
    k=g["knee"].values; flex=g["flexion_signal"].values
    start=int(np.argmin(flex)); clips[c]=np.roll(k,-start)  # start standing
meta=sq.groupby("clip_id")["split"].first()
def seqs(split,n=10,seed=0):
    ids=[c for c in clips if meta[c]==split]
    rng=np.random.default_rng(seed); rng.shuffle(ids)
    return [np.concatenate([clips[c] for c in ids[i:i+n]]) for i in range(0,len(ids)-n+1,n)]
val,test=seqs("val"),seqs("test")
GT={'5025965':7,'5034562':3,'6326821':2,'8026543':3,'8837221':5}  # 6892968 legs out of frame, excluded
pex={}
for vid in GT:
    d=pd.read_csv(ROOT/f"data/pexels/{vid}_angles.csv")
    pex[vid]=d["knee_mean"].rolling(3,min_periods=1).mean().dropna().values

def count_adaptive(k,bf,sf,bcap,sfloor,minf=3):
    lo,hi=np.percentile(k,2),np.percentile(k,90); rng=hi-lo
    if rng<25: return 0
    bottom=min(bcap,lo+bf*rng); standing=max(sfloor,min(155,lo+sf*rng))
    if standing-bottom<12: return 0
    return count_state_machine(k<=bottom,k>=standing,minf)
def mae(counts,gts): return float(np.mean(np.abs(np.array(counts,float)-np.array(gts,float))))

results=[]
for bf,sf,bcap,sfloor,minf in itertools.product([0.2,0.3,0.4,0.5],[0.65,0.75,0.85],[100,105,112,118],[110,120,130],[2,3,5]):
    vc=[count_adaptive(s,bf,sf,bcap,sfloor,minf) for s in val]
    pc=[count_adaptive(pex[v],bf,sf,bcap,sfloor,minf) for v in GT]
    obj=mae(vc,[10]*len(val))/10+mae(pc,list(GT.values()))/np.mean(list(GT.values()))
    results.append((obj,(bf,sf,bcap,sfloor,minf),mae(vc,[10]*len(val)),pc))
results.sort(key=lambda x:x[0])
print("TOP5 joint (obj, params bf/sf/bcap/sfloor/minf, valMAE, pexels counts gt",list(GT.values()),")")
for r in results[:5]: print([round(r[0],3),r[1],round(r[2],3),r[3]])
best=results[0][1]
def report(name,fn):
    vc=[fn(s) for s in val]; tc=[fn(s) for s in test]; pc={v:fn(pex[v]) for v in GT}
    print(name,"valMAE",round(mae(vc,[10]*len(val)),3),"testMAE",round(mae(tc,[10]*len(test)),3),
          "test counts",tc,"pexels",pc,"pexelsMAE",round(mae(list(pc.values()),list(GT.values())),3))
report("app105/155",lambda k:count_state_machine(k<=105,k>=155,3))
report("adaptive_best",lambda k:count_adaptive(k,*best))
# noise + shallow on test with best (fix shallow: compress toward hi)
for sigma in (2,4):
    rng=np.random.default_rng(7); noisy=[s+rng.normal(0,sigma,len(s)) for s in test]
    print(f"adaptive noise{sigma} testMAE",round(mae([count_adaptive(s,*best) for s in noisy],[10]*len(test)),3))
for fac in (0.7,0.55):
    sh=[np.percentile(s,95)-(np.percentile(s,95)-s)*fac for s in test]
    print(f"adaptive shallow{fac} counts",[count_adaptive(s,*best) for s in sh],
          "app",[count_state_machine(s<=105,s>=155,3) for s in sh])
json.dump({"best_params_bf_sf_bcap_sfloor_minf":best,"pexels_gt":GT},open(Path(__file__).with_name("hybrid_best.json"),"w"),indent=2)
