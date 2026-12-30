# Copyright 2026 Leon Boussen. All Rights Reserved.
"""`doctor`: is this PC ready? Looks at everything and changes nothing; --fix only downloads missing model files.

Prints a report for people on stderr and one JSON event for programs on stdout. Every check is
{"id", "ok", "level": ok|info|warn|error, "message", "fix"}; ok is false for warn and error."""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

from . import events, home as H
from .home import PLUGIN, TRACKER, read_json

PORT = 8443
RULES = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
PRIVATE_HELP = ("Only if this is your own trusted home or studio network: open Windows Settings > Network & internet > "
                "Wi-Fi (or Ethernet) > the properties of this network, and choose Private network. We do not open the port on "
                "Public networks, because there every stranger on the same Wi-Fi could reach this PC")
SETUP = ("Run the setup again: in Unreal from the Mango Motion panel, or setup.ps1 in " + TRACKER)
PHONES = os.path.join(TRACKER, "allow_phones.bat")

# One PowerShell call, because starting it is slow. It only reads.
PROBE = r"""
$ErrorActionPreference='SilentlyContinue'
$nets=@(Get-NetConnectionProfile | % { @{name=$_.Name; index=$_.InterfaceIndex; category="$($_.NetworkCategory)";
  ips=@(Get-NetIPAddress -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 | % { $_.IPAddress })} })
$fw=@(Get-NetFirewallProfile | % { @{name=$_.Name; on=[bool]($_.Enabled -eq 'True')} })
$procs=@(Get-CimInstance Win32_Process -Filter "Name='python.exe' or Name='pythonw.exe'" | % { @{pid=$_.ProcessId; parent=$_.ParentProcessId; cmd=$_.CommandLine} })
$own=@(Get-NetTCPConnection -State Listen -LocalPort 8443 | % { $p=Get-Process -Id $_.OwningProcess; @{pid=$_.OwningProcess; name=$p.ProcessName} })
$ue=& $env:MANGOMOTION_FIND_UNREAL
@{nets=$nets; firewall=$fw; procs=$procs; listeners=$own; unreal="$ue"} | ConvertTo-Json -Depth 4 -Compress
"""


def add_args(ap):
    ap.add_argument("--fix", action="store_true", help="download missing or damaged model files")
    ap.add_argument("--report", metavar="FILE", help="write the JSON event to this file instead of stdout")


def host_exe():
    """Full path of the program Windows really runs. A venv's python.exe only starts the base interpreter, and that is
    the one the firewall looks at. The kernel also resolves folder links, which uv uses."""
    if sys.platform != "win32":
        return os.path.realpath(sys.executable)
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = ctypes.c_void_p
    size, buf = ctypes.c_uint32(32768), ctypes.create_unicode_buffer(32768)
    if not k.QueryFullProcessImageNameW(ctypes.c_void_p(k.GetCurrentProcess()), 0, buf, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return os.path.realpath(buf.value)


def item(cid, level, message, fix=""):
    return {"id": cid, "ok": level in ("ok", "info"), "level": level, "message": message, "fix": fix}


def probe():
    if sys.platform != "win32":
        return {}
    env = dict(os.environ, MANGOMOTION_FIND_UNREAL=os.path.join(TRACKER, "find_unreal.ps1"))
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        r = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + PROBE], capture_output=True, env=env,
                           stdin=subprocess.DEVNULL, timeout=60)
        return json.loads(r.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return {}


# ---- the tracker itself

def check_python():
    v = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info[:2] != (3, 12):
        return item("python", "error", f"Python {v} is running, the tracker is made for 3.12", SETUP)
    return item("python", "ok", f"Python {v}")


def wanted(path):
    """{package: version} of a lock file."""
    with open(path, encoding="utf-8") as f:
        return dict(re.findall(r"^([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([^\s;\\]+)", f.read(), re.M))


def check_home():
    where, r = H.home(), H.ready()
    if not r.get("lock"):
        return item("home", "error", f"The setup in {where} is not complete", SETUP)
    try:
        same = r["lock"].lower() == _sha(H.lock_file())
    except OSError:
        return item("home", "error", "The Tracker folder of the plugin is incomplete", "Copy the whole plugin folder again")
    if not same:
        return item("home", "error", f"The packages in {where} belong to another version of the plugin", SETUP)
    other = read_json(os.path.join(os.environ.get("LOCALAPPDATA") or "", "MangoMotion", "install.json")).get("home")
    if other and os.path.normcase(os.path.realpath(other)) != os.path.normcase(os.path.realpath(where)):
        return item("home", "info", f"Installed in {where}. Unreal normally uses another one: {other}")
    return item("home", "ok", f"Installed in {where}")


def check_packages(lock=None):
    from importlib import metadata
    try:
        want = wanted(lock or H.lock_file())
    except OSError:
        return item("packages", "error", "The list of packages is missing", "Copy the whole plugin folder again")
    missing, other = [], []
    for name, ver in want.items():
        try:
            have = metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
            continue
        if have != ver:
            other.append(f"{name} {have} instead of {ver}")
    if missing:
        return item("packages", "error", "Missing packages: " + ", ".join(missing), SETUP)
    broken = []
    for mod in ("numpy", "scipy", "cv2", "mediapipe", "av", "aiohttp", "cryptography", "segno"):
        try:
            __import__(mod)
        except Exception as e:  # any failure to load means the same to the user
            broken.append(f"{mod} ({type(e).__name__}: {e})")
    if broken:
        return item("packages", "error", "These packages do not start: " + "; ".join(broken),
                    "Install the free Microsoft Visual C++ Redistributable x64 (https://aka.ms/vs/17/release/vc_redist.x64.exe; "
                    "Unreal Engine normally brings it along), then run the setup again")
    if other:
        return item("packages", "warn", "Other versions than tested: " + ", ".join(other), SETUP)
    return item("packages", "ok", f"All {len(want)} packages work")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def _download(m, path):
    import urllib.request
    tmp = path + ".download"
    try:
        with urllib.request.urlopen(m["url"], timeout=60) as r, open(tmp, "wb") as f:
            if not r.geturl().startswith("https://"):
                raise OSError("the download is not secure")
            shutil.copyfileobj(r, f, 1 << 20)
        if _sha(tmp) != m["sha256"]:
            raise OSError("the downloaded file is damaged")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def check_models(fix=False, folder=os.path.join(H.home(), "models"), listing=os.path.join(TRACKER, "models.json")):
    with open(listing, encoding="utf-8") as f:
        models = json.load(f)["models"]
    bad, notes = [], []
    for m in models:
        path = os.path.join(folder, m["file"])
        state = "missing" if not os.path.exists(path) else "damaged" if _sha(path) != m["sha256"] else None
        if state == "missing" and m["gpu"]:
            continue
        if state and fix:
            try:
                os.makedirs(folder, exist_ok=True)
                _download(m, path)
                notes.append(m["file"])
                continue
            except OSError as e:
                state += f", download failed: {e}"
        if state:
            bad.append(f"{m['file']} ({state})")
    if bad:
        return item("models", "error", "Model files: " + ", ".join(bad), SETUP + ". Or run doctor --fix")
    if not str(folder).isascii():
        return item("models", "error", "MediaPipe cannot open files in a folder with accents or other special characters: "
                    f"{folder}", "Run the setup with a simple folder such as D:\\MangoMotion")
    return item("models", "ok", "All model files are complete" + (f"; downloaded {', '.join(notes)}" if notes else ""))


def check_gpu():
    exe = shutil.which("nvidia-smi")
    name = ""
    if exe:
        try:
            r = subprocess.run([exe, "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True,
                               text=True, timeout=15, stdin=subprocess.DEVNULL)
            name = r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
        except (OSError, subprocess.SubprocessError):
            pass
    if not name:
        return item("gpu", "info", "No NVIDIA card found. That is fine: tracking runs on the processor")
    try:
        import onnxruntime
        if "CUDAExecutionProvider" in onnxruntime.get_available_providers():
            return item("gpu", "ok", f"{name}, GPU extras installed")
    except ImportError:
        pass
    return item("gpu", "info", f"{name}. The optional GPU extras are not installed (setup with -Gpu)")


def check_disk():
    free, drive = min((shutil.disk_usage(p).free / 1e9, os.path.splitdrive(p)[0] or p) for p in (H.home(), PLUGIN))
    msg = f"{free:.0f} GB free on {drive}"
    if free < 2:
        return item("disk", "error", msg, "Free some space: recordings need about 1 GB per camera for 10 minutes")
    return item("disk", "warn" if free < 15 else "ok", msg, "Free some space before a long recording" if free < 15 else "")


# ---- phones

def lan(info):
    """(ip, network) that phones should use; network is an entry of info["nets"] or None."""
    ip = None
    try:
        from .studio import net
        ip = net.lan_ip()
    except Exception:  # the studio part is optional here
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # asks the routing table, sends nothing
            try:
                s.connect(("10.255.255.255", 9))
                ip = s.getsockname()[0]
            except OSError:
                pass
    if not ip or ip.startswith("127."):
        return None, None
    return ip, next((n for n in info.get("nets") or [] if ip in (n.get("ips") or [])), None)


def check_network(info):
    ip, net = lan(info)
    if not ip:
        return item("network", "warn", "This PC is not on a network, so phones cannot connect. Videos and USB cameras work",
                    "Connect to the same Wi-Fi or router as the phones")
    if not net:
        return item("network", "info", f"Address for phones: {ip}. Windows did not say what kind of network it is")
    if net["category"] == "Public":
        return item("network", "warn", f"Address for phones: {ip}, but Windows marks '{net['name']}' as a Public network "
                    "and keeps phones out", PRIVATE_HELP)
    return item("network", "ok", f"Address for phones: {ip} ('{net['name']}', {net['category']} network)")


def firewall_rules():
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RULES) as k:
        for i in range(winreg.QueryInfoKey(k)[1]):
            v = winreg.EnumValue(k, i)[1]
            if isinstance(v, str):
                yield v


def _covers(ports, port):
    for p in ports:
        lo, _, hi = p.partition("-")
        if lo.isdigit() and int(lo) <= port <= int(hi or lo):
            return True
    return not ports


def judge(rules, exe, port, profile):
    """'allow', 'block' or None (Windows then blocks by default) for incoming TCP from the local network."""
    def norm(p):  # Windows may have stored the path with a folder link in it
        p = os.path.expandvars(p)
        return os.path.normcase(os.path.realpath(p) if os.path.basename(p).lower() == os.path.basename(exe).lower() else p)
    verdict = None
    for text in rules:
        f = {}
        for part in text.split("|"):
            k, eq, v = part.partition("=")
            if eq:
                f.setdefault(k, []).append(v)
        one = {k: v[0] for k, v in f.items()}
        if one.get("Active") != "TRUE" or one.get("Dir") != "In" or one.get("Protocol", "6") != "6":
            continue
        if not _covers(f.get("LPort", []) + f.get("LPort2_10", []), port) or ("Profile" in f and profile not in f["Profile"]):
            continue
        if "App" in one and norm(one["App"]) != norm(exe):
            continue
        # rules for services, store apps, single users or only part of the network say nothing about us
        if any(k in f for k in ("Svc", "AppPkgId", "LUOwn", "LUAuth", "RPort", "LA4", "LA42", "IF", "IFType")):
            continue
        if not ("App" in one or "LPort" in f):
            continue
        remote = f.get("RA4", []) + f.get("RA42", [])
        if remote and "LocalSubnet" not in remote:
            continue
        if one.get("Action") == "Block":
            return "block"
        if one.get("Action") == "Allow":
            verdict = "allow"
    return verdict


def check_firewall(info, rules=None, exe=None):
    if sys.platform != "win32":
        return item("firewall", "info", "Only checked on Windows")
    _, net = lan(info)
    profile = "Public" if net and net["category"] == "Public" else \
        "Domain" if net and net["category"].startswith("Domain") else "Private"
    on = {p["name"]: p["on"] for p in info.get("firewall") or []}
    if on.get(profile) is False:
        return item("firewall", "warn", f"Windows Firewall is off for {profile} networks: phones can connect, but so can others",
                    "Turn it on again in Windows Security, then run " + PHONES)
    try:
        exe = exe or host_exe()
        rules = list(firewall_rules() if rules is None else rules)
    except OSError as e:
        return item("firewall", "info", f"The firewall rules could not be read ({e})")
    now, private = (judge(rules, exe, PORT, p) for p in (profile, "Private"))
    if now == "allow":
        return item("firewall", "ok", f"Windows Firewall lets phones reach port {PORT}")
    if "block" in (now, private):
        return item("firewall", "warn", f"A Windows Firewall rule blocks {exe}. Windows makes one when somebody presses Cancel "
                    "in its question, and it is stronger than any rule that allows phones",
                    "Press Start, type wf.msc, open Inbound Rules, delete the python.exe rules with a red sign whose program is "
                    "the path above, then run " + PHONES)
    if private == "allow":
        return item("firewall", "warn", "The rule for phones is there, but it works on Private networks only and this one is "
                    "marked Public",
                    PRIVATE_HELP)
    return item("firewall", "warn", "Windows Firewall does not let phones in yet. Videos and USB cameras work without this",
                f"Run {PHONES} once (it asks for administrator permission)")


def check_ports(info):
    import socket
    who = info.get("listeners") or []
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
            s.bind(("0.0.0.0", PORT))
            free = True
        except OSError:
            free = False
    if free:
        return item("ports", "ok", f"Port {PORT} is free")
    name = f" by {who[0].get('name')} (process {who[0].get('pid')})" if who else ""
    if who and str(who[0].get("name", "")).startswith("python"):
        return item("ports", "info", f"Port {PORT} is used{name}: the camera studio is probably running")
    return item("ports", "warn", f"Port {PORT} is used{name}", "Close that program. The studio would take the next free "
                f"port, but the firewall rule for phones is only for {PORT}")


def leftovers(procs, me):
    """Tracker processes that are not this one or its parents."""
    parent, skip = {p["pid"]: p.get("parent") for p in procs}, set()
    while me and me not in skip:
        skip.add(me)
        me = parent.get(me)
    found = {p["pid"]: p for p in procs if p["pid"] not in skip and re.search(r"-m\s+mangomotion\b", p.get("cmd") or "")}
    return [p for p in found.values() if p.get("parent") not in found]  # the venv launcher and its child count once


def check_processes(info):
    left = leftovers(info.get("procs") or [], os.getpid())
    if not left:
        return item("processes", "ok", "No other tracker is running")
    return item("processes", "info", "A tracker is running: " + ", ".join(
        f"process {p['pid']} ({(re.search(r'mangomotion\W+(\w+)', p['cmd']) or ['', 'unknown'])[1]})" for p in left)
        + ". If Mango Motion is closed, end it in Task Manager")


# ---- Unreal

def check_unreal(info):
    ue = info.get("unreal")
    if not ue:
        return item("unreal", "warn", "Unreal Engine 5.8 was not found. Tracking and BVH export work without it",
                    "Install 5.8 with the Epic Games Launcher, or set the environment variable MANGOMOTION_UE to its folder")
    v = read_json(os.path.join(ue, "Engine", "Build", "Build.version"))
    return item("unreal", "ok", f"Unreal Engine {v.get('MajorVersion')}.{v.get('MinorVersion')}.{v.get('PatchVersion')} in {ue}")


def compiled(plugin):
    """(BuildId, DLL files) of the compiled plugin. A project that only refers to the plugin keeps the DLLs in its own folder."""
    holder = os.path.dirname(os.path.dirname(plugin))     # the project, or the folder that has Plugins and a project side by side
    projects = [os.path.dirname(p) for p in glob.glob(os.path.join(glob.escape(holder), "*.uproject")) +
                glob.glob(os.path.join(glob.escape(holder), "*", "*.uproject"))]
    for base in (plugin, *projects):
        folder = os.path.join(base, "Binaries", "Win64")
        mods = read_json(os.path.join(folder, "UnrealEditor.modules"))
        files = [os.path.join(folder, (mods.get("Modules") or {}).get(n) or "-") for n in ("MangoMotion", "MangoMotionEditor")]
        if all(map(os.path.exists, files)):
            return mods.get("BuildId"), files
    return None


def check_plugin(info, plugin=PLUGIN):
    if not os.path.exists(os.path.join(plugin, "MangoMotion.uplugin")):
        return item("plugin", "info", "The tracker is not in a plugin folder, so there is nothing to check here")
    developer = os.path.exists(os.path.join(plugin, "..", "..", "tools", "build.bat"))
    fix = "Developers: run setup.bat build" if developer else \
        "Download the plugin for your Unreal version again, or let Unreal compile it (needs Visual Studio)"
    built = compiled(plugin)
    if not built:
        return item("plugin", "warn" if info.get("unreal") else "info", "The plugin is not compiled. Unreal needs that, the tracker does not", fix)
    v = read_json(os.path.join(info["unreal"], "Engine", "Build", "Build.version")) if info.get("unreal") else {}
    ids = {str(v[k]) for k in ("CompatibleChangelist", "Changelist") if v.get(k)}
    if ids and str(built[0]) not in ids:
        return item("plugin", "warn", "The plugin was compiled for another Unreal version", fix)
    dll = min(map(os.path.getmtime, built[1]))
    newer = [f for d, _, fs in os.walk(os.path.join(plugin, "Source")) for f in fs if os.path.getmtime(os.path.join(d, f)) > dll + 2]
    if newer and developer:
        return item("plugin", "info", f"The plugin source is newer than the compiled plugin ({len(newer)} files). Run tools\\build.bat")
    return item("plugin", "ok", "The plugin is compiled and fits")


TITLES = {"python": "Python", "home": "Folder", "packages": "Packages", "models": "Models", "gpu": "Graphics", "disk": "Disk",
          "network": "Network", "firewall": "Firewall", "ports": "Port", "processes": "Running", "unreal": "Unreal",
          "plugin": "Plugin"}


def report(checks, out=sys.stderr):
    mark = {"ok": "OK  ", "info": "note", "warn": "WARN", "error": "FAIL"}
    print("\nMango Motion check\n", file=out)
    for c in checks:
        print(f"  {mark[c['level']]}  {TITLES.get(c['id'], c['id']):<10} {c['message']}", file=out)
    todo = [c for c in checks if c["fix"] and not c["ok"]]
    if todo:
        print("\nTo fix:", file=out)
        for c in todo:
            print(f"  - {TITLES.get(c['id'], c['id'])}: {c['fix']}.", file=out)
    else:
        print("\nEverything is ready.", file=out)
    out.flush()


def run(a):
    checks = []

    def add(cid, fn, *args):
        try:
            checks.append(fn(*args))
        except Exception as e:  # one broken check must not hide the others
            checks.append(item(cid, "warn", f"This check did not work ({type(e).__name__}: {e})", "Tell the Mango Motion maintainer"))
    add("python", check_python)
    add("home", check_home)
    add("packages", check_packages)
    add("models", check_models, a.fix)
    add("gpu", check_gpu)
    add("disk", check_disk)
    info = probe()
    for name, fn in (("network", check_network), ("firewall", check_firewall), ("ports", check_ports),
                     ("processes", check_processes), ("unreal", check_unreal), ("plugin", check_plugin)):
        add(name, fn, info)
    report(checks)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump({"event": "doctor", "checks": checks}, f)
    else:
        events.emit("doctor", checks=checks)
