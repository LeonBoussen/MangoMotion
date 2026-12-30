# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Drives the multi-camera subsystem inside an editor against tools/dev/fake_studio.py: set up, record, process, import, export, and every fault.
Run through tools\\studio_check.bat. Results are the STUDIO lines in MocapStudio\\Saved\\Logs\\studio.log."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import json, os, time, unreal
FAKE = ROOT + "/_scratch/unreal/faketracker"; OUT = ROOT + "/_scratch/unreal/export"
unreal.get_default_object(unreal.MangoMotionSettings).set_editor_property("tracker_home", FAKE)
unreal.get_default_object(unreal.MangoMotionSettings).set_editor_property("takes_directory", ROOT + "/_scratch/unreal/takes")
S = unreal.get_editor_subsystem(unreal.MangoMotionStudioSubsystem); T = unreal.get_editor_subsystem(unreal.MangoMotionTrackerSubsystem); P = unreal.MangoMotionStudioPhase
LIB = unreal.MangoMotionEditorLibrary; bad = []


def check(ok, what):
    unreal.log(f"STUDIO {'ok  ' if ok else 'FAIL'} {what}")
    if not ok: bad.append(what)


def fault(name):
    with open(FAKE + "/mode.txt", "w") as f: f.write(name)


def until(cond, limit, what):
    t = time.time()
    while not cond():
        if time.time() - t > limit: check(False, f"timeout: {what} (status: {S.get_status()} / {T.get_status()})"); return
        yield
    check(True, f"{what} after {time.time() - t:.1f} s")


def script():
    fault("")
    check(not S.start_recording("X", 0, 0) and "Set up" in S.get_error(), "record without a server explains itself: " + S.get_error())
    check(S.start_studio(), "start")
    yield from until(lambda: S.get_phase() == P.READY, 15, "ready")
    check(not S.start_recording("X", 0, 0) and "camera" in S.get_error(), "record without cameras: " + S.get_error())
    yield from until(lambda: len(S.get_state().cameras) == 3, 15, "three phones joined")
    yield from until(lambda: len(S.get_usb_cameras()) == 2, 5, "usb list")
    S.set_usb_camera(1, True); yield from until(lambda: len(S.get_state().cameras) == 4, 5, "usb camera joined")
    S.remove_camera("cam3"); yield from until(lambda: len(S.get_state().cameras) == 3, 5, "camera removed")
    S.set_camera("cam2", "Face phone", "face"); yield from until(lambda: any(c.label == "Face phone" and c.role == "face" for c in S.get_state().cameras), 5, "label and role")
    check(not S.start_recording("X", 12, 0), "bad height: " + S.get_error())
    check(S.start_recording("Check Scene", 178, 2), "record with countdown"); check(S.get_phase() == P.COUNTDOWN, S.get_status())
    yield from until(lambda: S.get_countdown() > 0, 3, "countdown runs"); S.stop_recording(); yield from until(lambda: S.get_phase() == P.READY, 5, "countdown cancelled"); check(S.get_session_path() == "", "nothing recorded")
    S.start_recording("Check Scene", 178, 1); yield from until(lambda: S.get_state().recording, 6, "recording")
    check(not S.stop_studio(), "no shutdown while recording: " + S.get_error())
    yield from until(lambda: S.get_elapsed() > 2, 6, "elapsed runs"); S.stop_recording(); check(S.get_phase() == P.UPLOADING, S.get_status())
    yield from until(lambda: S.get_phase() == P.READY, 12, "footage arrived"); d = S.get_session_path(); check(d.endswith("Check_Scene"), d)
    check(not T.process_session(ROOT + "/media", "X"), "not a session: " + T.get_status())
    check(T.process_session(d, "CheckScene", 178), "process"); yield from until(lambda: not T.is_running(), 20, "processed")
    q = T.get_quality(); f = list(T.get_last_take_files()); check(q.score == 86 and len(q.cameras) == 3 and len(f) == 2, f"quality {q.score} {list(q.advice)} files {f}")
    G = "/Game/MetaHumans/VidMH_Geo/VidMH_"; an = {}
    for k, m in (("body", "Body"), ("face", "Head")):
        a = LIB.import_take([x for x in f if k in x][0], unreal.load_asset(G + m), "/Game/Mocap/Test", "AS_Check_" + k); an[k] = a
        check(bool(a) and LIB.save_asset(a) and os.path.exists(f"{ROOT}/MocapStudio/Content/Mocap/Test/AS_Check_{k}.uasset"), k + " imported and saved")
        check(LIB.find_take_file(a).lower().endswith(k + ".vmtake.json"), "take is remembered: " + LIB.find_take_file(a))
        x = f"{OUT}/Check_{k}.fbx"; check(LIB.export_fbx(a, x) and os.path.getsize(x) > 1000, f"fbx {os.path.getsize(x) if os.path.exists(x) else 0} bytes")
    check(not LIB.export_fbx(an["body"], OUT + "/a.txt"), "wrong extension refused")
    vids = [ROOT + "/media/clips/sands.webm", ROOT + "/media/clips/two_step.webm"]
    check(T.make_session(vids, ROOT + "/media/clips/sa_Blinking.webm", "FromFiles", 0), "session from files"); yield from until(lambda: not T.is_running(), 15, "made")
    j = json.load(open(T.get_session_path() + "/session.json")); check([c["role"] for c in j["cameras"]] == ["body", "body", "face"], T.get_session_path())
    check(not T.make_session(["D:/none.mp4"], "", "X", 0), "missing video: " + T.get_status())
    S.stop_studio(); yield from until(lambda: S.get_phase() == P.OFF, 10, "off"); check(S.get_error() == "", "no error after a normal stop")
    fault("nostart"); S.start_studio(); yield from until(lambda: S.get_phase() == P.OFF, 15, "failed start noticed"); check("8443" in S.get_status(), S.get_status())
    fault("refuse"); S.start_studio(); yield from until(lambda: S.get_phase() == P.READY and len(S.get_state().cameras) == 3, 15, "up again")
    S.start_recording("R", 0, 0); yield from until(lambda: "storage" in S.get_error(), 5, "refusal is shown: "); check(S.get_phase() == P.READY, S.get_status())
    fault("crash"); yield from until(lambda: S.get_phase() == P.OFF, 25, "crash noticed"); check("unexpectedly" in S.get_status(), S.get_status())
    fault("hang"); S.start_studio(); yield from until(lambda: "does not answer" in S.get_status(), 45, "hang noticed"); S.stop_studio(); yield from until(lambda: S.get_phase() == P.OFF, 12, "hung server removed")
    fault(""); unreal.get_default_object(unreal.MangoMotionSettings).set_editor_property("tracker_home", "D:/nowhere"); check(not S.start_studio() and "not installed" in S.get_status(), S.get_status())
    unreal.get_default_object(unreal.MangoMotionSettings).set_editor_property("tracker_home", FAKE); S.start_studio(); yield from until(lambda: S.get_phase() == P.READY, 15, "running at editor exit")


run = script(); t0 = time.time(); n = [0]; busy = []
def tick(dt):
    n[0] += 1
    if n[0] < 60 or busy: return     # saving ticks Slate again
    busy.append(1)
    try:
        if time.time() - t0 > 400: raise RuntimeError("time limit")
        next(run); busy.clear(); return
    except StopIteration: unreal.log(f"STUDIO DONE failures={len(bad)} {bad}")
    except Exception as e: unreal.log_error(f"STUDIO BROKEN {e!r}")
    unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
