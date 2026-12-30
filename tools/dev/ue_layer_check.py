# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Adds a face layer to an already open body cutscene (what the panel does) and measures the gap between body and head."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import ctypes, os, unreal
U = ctypes.windll.user32
def focused():
    p = ctypes.c_ulong(); U.GetWindowThreadProcessId(U.GetForegroundWindow(), ctypes.byref(p)); return p.value == os.getpid()
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/Mocap/L_Studio"); lib = unreal.MangoMotionEditorLibrary; F = "/Game/Mocap/TmpLayer"
mh = [a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors() if a.get_actor_label() == "Performer_MetaHuman"][0]
G = "/Game/MetaHumans/VidMH_Geo/VidMH_"; L = unreal.LevelSequenceEditorBlueprintLibrary; T = ROOT + "/media/takes/"; st = {"n": -60, "bad": 0}
b = lib.import_take(T + "two_step_body.vmtake.json", unreal.load_asset(G + "Body"), F, "B"); f = lib.import_take(T + "sa_Blinking_face.vmtake.json", unreal.load_asset(G + "Head"), F, "F")
def rep(tag, check=True):
    x, y = mh.body.get_socket_location("head"), mh.face.get_socket_location("head"); g = (x - y).length(); st["bad"] += check and g > 2
    p = mh.face.get_post_process_instance(); c = p.get_curve_value("CTRL_expressions_eyeBlinkL") if p else None
    unreal.log(f"LAYER {tag}: focused={focused()} t={L.get_current_time()} gap={g:.1f} body_z={x.z:.0f} mode={mh.face.get_animation_mode()} anim={type(mh.face.get_anim_instance()).__name__} post={type(p).__name__ if p else None} tick={mh.face.is_component_tick_enabled()} blink={c}")
def go(t): L.set_current_time(t); L.refresh_current_level_sequence()
def build(): st["s"] = lib.build_cutscene(F, "S", mh, b); L.open_level_sequence(st["s"])
def add(): lib.set_face_layer(st["s"], mh, f); L.open_level_sequence(st["s"])
STEPS = {0: build, 20: lambda: go(75), 35: lambda: rep("body only"), 40: add, 60: lambda: rep("face added"), 65: lambda: go(90), 80: lambda: rep("scrubbed"), 85: lambda: mh.refresh_pose(), 95: lambda: rep("refresh_pose"),
 100: lambda: L.play(), 150: lambda: rep("playing"), 155: lambda: (L.pause(), L.close_level_sequence()), 175: lambda: L.open_level_sequence(st["s"]), 190: lambda: go(75), 210: lambda: rep("reopened"), 215: add, 235: lambda: go(90), 250: lambda: rep("face replaced")}
def tick(dt):
    n = st["n"]; st["n"] += 1
    if n % 5 == 0 and focused(): U.SetForegroundWindow(U.GetShellWindow())      # worst case: another window has focus
    try:
        if n in STEPS: STEPS[n]()
    except Exception as e: unreal.log(f"LAYER step {n} error {e}"); st["bad"] += 1
    if n == 260: unreal.log(f"LAYER RESULT {'PASS' if not st['bad'] else 'FAIL ' + str(st['bad'])}"); unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
