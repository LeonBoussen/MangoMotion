"""Unpacks the packaged plugin into a new, empty Blueprint-only project and uses it there without compiling anything: import a body and a face
take, build a cutscene with a face layer, export BVH. This file runs twice: as the check, and inside Unreal with the environment MM_CHECK."""
import glob, json, os, re, shutil, subprocess, sys, time, zipfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
TAKES = ROOT + "/media/takes/"; BODY, FACE = TAKES + "two_step_body.vmtake.json", TAKES + "sa_Blinking_face.vmtake.json"
MARK = "NEWPROJECT"


def inside():
    import unreal
    bad = []
    def check(ok, what):
        unreal.log(f"{MARK} {'ok  ' if ok else 'FAIL'} {what}"); bad.append(what) if not ok else None
        return ok
    try:
        lib, F = unreal.MangoMotionEditorLibrary, "/Game/MangoMotionCheck"
        actor = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(unreal.MangoMotionPerformer, unreal.Vector())
        body, face = (unreal.load_asset(p) for p in ("/MetaHumanCharacter/Body/IdentityTemplate/SKM_Body", "/MetaHumanCharacter/Face/SKM_Face"))
        check(body and face, "Unreal's own MetaHuman body and face are there")
        b, f = lib.import_take(BODY, body, F, "AS_Body"), lib.import_take(FACE, face, F, "AS_Face")
        n = json.load(open(BODY))["frame_count"]
        check(b and b.get_play_length() > 1 and abs(b.get_play_length() * 30 - n) < 3, f"body take imported, {b.get_play_length() if b else 0:.1f} s")
        AL = unreal.AnimationLibrary; curves = [str(c) for c in AL.get_animation_curve_names(f, unreal.RawCurveTrackTypes.RCT_FLOAT)] if f else []
        check(any("eyeBlink" in c for c in curves), f"face take imported, {len(curves)} curves")
        s = lib.build_cutscene(F, "LS_Check", actor, b)
        check(s and lib.set_face_layer(s, actor, f, 0.5), "cutscene with a face layer")
        def anims(q): return [x for b in q.get_bindings() for t in b.get_tracks() if isinstance(t, unreal.MovieSceneSkeletalAnimationTrack) for x in t.get_sections()]
        check(s and len(anims(s)) == 2, "the cutscene has two animation sections")
        check(all(lib.save_asset(a) for a in (b, f, s) if a), "saved")
    except Exception as e: check(False, f"{type(e).__name__}: {e}")
    unreal.log(f"{MARK} RESULT {'FAIL' if bad else 'PASS'}")


def tree(folder): return {os.path.relpath(os.path.join(d, f), folder): os.path.getmtime(os.path.join(d, f)) for d, _, fs in os.walk(folder) for f in fs}


def main():
    zips = sys.argv[1:] or sorted((z for z in glob.glob(ROOT + "/dist/MangoMotion-*.zip") if "Source" not in z), key=os.path.getmtime)
    if not zips: sys.exit("FAIL no package in dist; run tools\\package_plugin.bat first")
    P = f"{ROOT}/_scratch/newproject/{time.strftime('%m%d_%H%M%S')}"; plugin = P + "/Plugins/MangoMotion"; log = P + "/check.log"; bad = []
    os.makedirs(P + "/Plugins")
    with zipfile.ZipFile(zips[-1]) as z: z.extractall(P + "/Plugins")
    with open(P + "/NewProject.uproject", "w") as f:
        json.dump({"FileVersion": 3, "EngineAssociation": "5.8", "Plugins": [{"Name": n, "Enabled": True} for n in ("MangoMotion", "MetaHumanCharacter")]}, f)
    ue = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ROOT + "/tools/find_unreal.ps1"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
    env = {k: v for k, v in os.environ.items() if k != "UE_SDKS_ROOT"} | {"MM_CHECK": "1", "UE-LocalDataCachePath": ROOT.replace("/", "\\") + "\\_ddc"}
    before = tree(plugin); t0 = time.time(); print(f"{zips[-1]}\n{P}\nStarting Unreal, this takes some minutes ...", flush=True)
    subprocess.run([ue + "/Engine/Binaries/Win64/UnrealEditor-Cmd.exe", P + "/NewProject.uproject", "-run=pythonscript", "-script=" + os.path.abspath(__file__).replace(os.sep, "/"), "-unattended",
                    "-nullrhi", "-nosplash", "-nosound", "-nopause", "-NoMetaHumanAccountPortalLoginFallback", "-stdout", "-abslog=" + log], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1500)
    text = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
    for m in re.findall(MARK + r" (ok .*|FAIL.*)", text): print(" ", m)
    if f"{MARK} RESULT PASS" not in text:
        bad.append("the steps in Unreal"); print("\n".join(re.findall(r"^.*(?:Error|MangoMotion).*$", text, re.M)[:25]))
    ours = [l for l in text.splitlines() if re.search(r"(Warning|Error):", l) and re.search(r"Motion ?Mango", l) and MARK not in l]
    if ours: print("  Unreal's messages about the plugin:", *ours[:10], sep="\n    ")
    out = P + "/check.bvh"; tracker = plugin + "/Content/Python/Tracker"
    r = subprocess.run([sys.executable, "-B", "-u", "-m", "mangomotion", "export", "--take", BODY, "--take", FACE, "--out", out], cwd=tracker, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    ok = r.returncode == 0 and os.path.exists(out) and open(out).read(9) == "HIERARCHY"; print("  ok   BVH export" if ok else f"  FAIL BVH export {r.stdout[-300:]}")
    if not ok: bad.append("BVH export")
    changed = sorted(k for k, v in tree(plugin).items() if before.get(k) != v)
    if changed: bad.append("files written into the plugin folder"); print("  FAIL written into the plugin folder:", changed[:10])
    print(f"{'FAIL: ' + ', '.join(bad) if bad else 'PASS'}  ({time.time() - t0:.0f} s)   log: {log}"); sys.exit(bool(bad))


if os.environ.get("MM_CHECK"): inside()
else: main()
