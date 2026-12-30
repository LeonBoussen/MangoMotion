"""Full chain over MCP: video -> take -> AnimSequence -> cutscene -> face layer."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import json, os, sys, time
sys.argv = ["x", "25"]; exec(open(ROOT + "/tools/dev/mcp_check.py").read().split('txt = json.dumps')[0], globals())
def vm(n, **a):
    r = call("call_tool", toolset_name="mangomotion_ue.toolset.MangoMotionToolset", tool_name=n, arguments=a)["result"]; t = r["content"][0]["text"]
    if r.get("isError"): raise SystemExit(f"{n} FAILED {t[:400]}")
    try: return json.loads(t).get("returnValue")
    except ValueError: raise SystemExit(f"{n} FAILED {t[:400]}")
while not os.path.exists(ROOT + "/_scratch/live_done"): time.sleep(.5)
def track(mode, clip):
    t0 = time.time(); vm("track_video", mode=mode, video_path=clip, take_name="Chain")
    while True:
        s = json.loads(vm("tracker_status"))
        if not s["running"]: break
        time.sleep(1)
    print(mode, f"{time.time()-t0:.0f}s", s); return s["take_files"][0]
G = "/Game/MetaHumans/VidMH_Geo/VidMH_"
b = vm("import_take", take_file=track("body", ROOT + "/media/clips/step_demo.ogv"), skeletal_mesh=G + "Body", folder="/Game/Mocap/Test", asset_name="AS_Chain_Body"); print(b)
s = vm("build_cutscene", actor_label="Performer_MetaHuman", body_anim=b, folder="/Game/Mocap/Test", asset_name="LS_Chain"); print(s)
f = vm("import_take", take_file=track("face", ROOT + "/media/clips/sa_Blinking.webm"), skeletal_mesh=G + "Head", folder="/Game/Mocap/Test", asset_name="AS_Chain_Face"); print(f)
print("face layer:", vm("set_face_layer", sequence=s, actor_label="Performer_MetaHuman", face_anim=f, offset_seconds=0.5)); open(ROOT + "/_scratch/chain_done", "w").close()
