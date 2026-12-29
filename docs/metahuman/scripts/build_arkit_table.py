"""Plain python: turn _PA_MetaHuman_ARKit_Mapping.t3d (from dump_facts.py) into arkit_to_ctrl.json."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))).replace(os.sep, "/")
import re,json,sys,os
OUT=sys.argv[1] if len(sys.argv)>1 else ROOT + "/docs/metahuman"
RAW=sys.argv[2] if len(sys.argv)>2 else OUT
UE=os.environ.get("UE_ROOT",r"C:\Program Files\Epic Games\UE_5.8")
t=open(os.path.join(RAW,"_PA_MetaHuman_ARKit_Mapping.t3d"),encoding="utf-8",errors="replace").read()
t = t if "PoseContainer" in t else open(os.path.join(RAW,"_PA_MetaHuman_ARKit_Mapping.t3d"),encoding="utf-16").read()
line=[l for l in t.splitlines() if "PoseContainer=" in l][0]
poses=re.findall(r'"([^"]*)"',re.search(r'PoseFNames=\(([^)]*)\)',line).group(1))
data=[[float(x) for x in m.split(",")] if m else [] for m in re.findall(r'(?<!Source)CurveData=\(([^)]*)\)',line)]
src=[[float(x) for x in m.split(",")] if m else [] for m in re.findall(r'SourceCurveData=\(([^)]*)\)',line)]
cur=line[line.index("Curves=("):]
names=re.findall(r'CurveName="([^"]+)"',cur)
print("poses",len(poses),"CurveData",len(data),"SourceCurveData",len(src),"curves",len(names),[len(x) for x in data[:3]])
print(cur[:300]); print(line[-600:])
use = data if len(data)==len(poses) else [[a-b for a,b in zip(s,src[0])] for s in src]
# canonical case from the shipped source
canon={}
base=os.path.join(UE,"Engine","Plugins","MetaHuman","MetaHumanAnimator","Source","MetaHumanSpeech2Face","Private","DataDefs.h")
for f in (base, os.path.join(UE,r"Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\Source\MetaHumanCoreTech\Private\GuiToRawControlsUtils.cpp")):
    if os.path.exists(f):
        for n in re.findall(r'CTRL_expressions_\w+',open(f,encoding="utf-8",errors="replace").read()): canon.setdefault(n.lower(),n)
print("canon",len(canon))
table={};other={}
for p,row in zip(poses,use):
    if p=="Default" or p.startswith("Pose_"): continue
    k=p[0].lower()+p[1:]
    nz={names[i]:round(v,6) for i,v in enumerate(row) if abs(v)>1e-5}
    table[k]={canon.get(n.lower(),n):v for n,v in nz.items() if n.lower().startswith("ctrl_")}
    other[k]={n:v for n,v in nz.items() if not n.lower().startswith("ctrl_")}
json.dump(table,open(os.path.join(OUT,"arkit_to_ctrl.json"),"w"),indent=1)
print(json.dumps(table)); print("len",len(table)); print({k:len(v) for k,v in other.items()})
