"""Builds a self-contained Unreal AutoSDK (MSVC 14.44 + Win SDK 22621 + NetFx SDK) without admin rights.
Every payload comes from Microsoft's Visual Studio manifest and is SHA-256 checked."""
import json, re, sys, hashlib, zipfile, subprocess, shutil, urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote
ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent/"toolchain"; DL = ROOT/"dl"; PK = DL/"payloads"; PK.mkdir(parents=True, exist_ok=True)
W64 = ROOT/"AutoSDK"/"HostWin64"/"Win64"
VER = "14.44.35207"
if (W64/"VS2022"/VER/"bin/Hostx64/x64/cl.exe").exists() and (W64/"Windows Kits/NETFXSDK").exists():
    print("The compiler is already there"); sys.exit(0)
def https(url):
    if not url.startswith("https://"): raise RuntimeError(f"not HTTPS: {url}")
    r = urllib.request.urlopen(url, timeout=120)
    if not r.geturl().startswith("https://"): raise RuntimeError(f"not HTTPS: {r.geturl()}")
    return r
if not (DL/"vs17.json").exists():  # the channel file names the manifest; aka.ms and visualstudio.microsoft.com are Microsoft's
    channel = json.load(https("https://aka.ms/vs/17/release/channel"))
    item = next(i for i in channel["channelItems"] if i["type"] == "Manifest")
    with https(item["payloads"][0]["url"]) as r: (DL/"vs17.part").write_bytes(r.read())
    (DL/"vs17.part").replace(DL/"vs17.json")
pk = {}
for p in json.load(open(DL/"vs17.json", encoding="utf-8-sig"))["packages"]:
    pk.setdefault(p["id"].lower(), []).append(p)
def get(pid):
    c = pk[pid.lower()]
    return next((p for p in c if p.get("language") in (None, "en-US", "neutral")), c[0])
def fetch(pl, sub):
    f = PK/sub/pl["fileName"].replace("\\", "/").split("/")[-1]; f.parent.mkdir(parents=True, exist_ok=True)
    want = pl["sha256"].lower()
    for _ in range(3):
        if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == want: return f
        with https(pl["url"].replace("http://", "https://", 1)) as r, open(f, "wb") as o: shutil.copyfileobj(r, o, 1 << 20)
    raise RuntimeError(f"hash mismatch {f}")
V = "Microsoft.VC.14.44.17.14."
VC = [V+s for s in ("Tools.HostX64.TargetX64.base","Tools.HostX64.TargetX64.Res.base","Premium.Tools.HostX64.TargetX64.base",
  "CRT.Headers.base","CRT.x64.Desktop.base","CRT.x64.Store.base","CRT.Source.base","CRT.Redist.X64.base","ATL.Headers.base",
  "ATL.X64.base","ASAN.Headers.base","ASAN.X64.base","PGO.Headers.base","PGO.X64.base")]
SDK = ["Windows SDK for Windows Store Apps Tools-x86_en-us.msi","Windows SDK for Windows Store Apps Headers-x86_en-us.msi",
  "Windows SDK for Windows Store Apps Headers OnecoreUap-x86_en-us.msi","Windows SDK for Windows Store Apps Libs-x86_en-us.msi",
  "Universal CRT Headers Libraries and Sources-x86_en-us.msi","Windows SDK Desktop Headers x86-x86_en-us.msi",
  "Windows SDK Desktop Headers x64-x86_en-us.msi","Windows SDK OnecoreUap Headers x86-x86_en-us.msi",
  "Windows SDK OnecoreUap Headers x64-x86_en-us.msi","Windows SDK Desktop Libs x64-x86_en-us.msi",
  "Windows SDK Desktop Tools x64-x86_en-us.msi","Windows SDK Signing Tools-x86_en-us.msi"]
ex = ThreadPoolExecutor(12)
vsix = list(ex.map(lambda a: fetch(a[1], a[0]), [(i, pl) for i in VC for pl in get(i)["payloads"]]))
sdk = {x["fileName"].replace("\\","/").split("/")[-1]: x for x in get("Win11SDK_10.0.22621")["payloads"]}
missing = [m for m in SDK if m not in sdk]; print("SDK msi not in manifest:", missing)
msis = list(ex.map(lambda m: fetch(sdk[m], "sdk"), [m for m in SDK if m in sdk]))
cabs = {c for m in msis for c in re.findall(r"[0-9a-f]{32}\.cab", m.read_bytes().decode("latin1"))}
list(ex.map(lambda c: fetch(sdk[c], "sdk"), [c for c in cabs if c in sdk]))
nfx = list(ex.map(lambda x: fetch(x, "netfx"), get("Microsoft.Net.4.6.2.SDK")["payloads"]))
print("downloads ok", len(vsix), len(msis), len(cabs), flush=True)
st = ROOT/"stage"; st.mkdir(exist_ok=True)
for v in vsix:
    with zipfile.ZipFile(v) as z:
        for n in z.namelist():
            if n.startswith("Contents/") and not n.endswith("/"):
                o = st/"vs"/unquote(n[9:]); o.parent.mkdir(parents=True, exist_ok=True); o.write_bytes(z.read(n))
for m in msis + [f for f in nfx if f.suffix == ".msi"]:
    r = subprocess.run(f'msiexec /a "{m}" /quiet /qn TARGETDIR="{st/"msi"}"').returncode
    print(r, m.name, flush=True)
    if r: sys.exit(f"msiexec failed {r}")
# --- the folder layout Unreal's AutoSDK expects
def put(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists(): shutil.copytree(src, dst, dirs_exist_ok=True)
    else: shutil.move(src, dst)
vc, out = st/"vs"/"VC", W64/"VS2022"/VER
put(vc/"Tools"/"MSVC"/VER, out)
for f in (vc/"Auxiliary"/"VS"/"include", vc/"Auxiliary"/"VS"/"lib"):
    if f.exists(): put(f, out/f.name)
redist = next((vc/"Redist"/"MSVC").glob("14.*"), None)
if redist: put(redist, out/"redist")
for kit in ("10", "NETFXSDK"):  # the packages do not agree on where "Windows Kits" sits
    for src in list((st/"msi").rglob(f"Windows Kits/{kit}")): put(src, W64/"Windows Kits"/kit)
need = [out/"bin/Hostx64/x64/cl.exe", W64/"Windows Kits/10/Include/10.0.22621.0/um/windows.h", W64/"Windows Kits/NETFXSDK"]
if missing := [str(p) for p in need if not p.exists()]: sys.exit(f"Incomplete compiler, missing {missing}")
shutil.rmtree(st); shutil.rmtree(PK)
print("The compiler is ready in", ROOT/"AutoSDK")
