# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Editor side of face_check.bat: the panel opens on a copy of LS_Demo, as if a face is added another day. Writes the layers of the cutscene to
_scratch/unreal/face_layers.json every second; quits, and removes its own assets, when _scratch/unreal/face_quit appears or after 10 minutes."""
import json, os, time
import unreal
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
W = ROOT + "/_scratch/unreal/"; SEQ = "/Game/Mocap/Test/LS_FaceFlow"; ANIM = "/Game/Mocap/AS_FaceFlow_Face"; EAL = unreal.EditorAssetLibrary; LL = unreal.LevelSequenceEditorBlueprintLibrary
SET = unreal.get_default_object(unreal.MangoMotionSettings); SET.set_editor_property("phone_network_address", "127.0.0.1"); SET.set_editor_property("takes_directory", W + "takes_face")
os.makedirs(W, exist_ok=True)
for f in ("face_quit", "face_layers.json"):
    if os.path.exists(W + f): os.remove(W + f)
for a in (SEQ, ANIM):
    if EAL.does_asset_exist(a): EAL.delete_asset(a)
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/Mocap/L_Studio")
seq = EAL.duplicate_asset("/Game/Mocap/LS_Demo", SEQ); EAL.save_loaded_asset(seq)
for b in seq.get_bindings():
    if b.get_name() == "Face": [b.remove_track(t) for t in b.get_tracks()]
n = [0]; t0 = time.time()
def layers():
    out = {"playing": LL.is_playing(), "time": LL.get_current_time(), "end": seq.get_playback_end_seconds()}
    for b in seq.get_bindings():
        for t in b.get_tracks():
            for s in t.get_sections():
                if isinstance(s, unreal.MovieSceneSkeletalAnimationSection): out[b.get_name()] = [s.get_editor_property("params").animation.get_name(), round(s.get_start_frame_seconds(), 3), round(s.get_end_frame_seconds(), 3)]
    return out
def tick(dt):
    n[0] += 1
    if n[0] == 60: LL.open_level_sequence(seq); unreal.get_editor_subsystem(unreal.EditorUtilitySubsystem).spawn_registered_tab_by_id("MangoMotion"); unreal.log("FACE READY")
    if n[0] > 60 and n[0] % 10 == 0:
        with open(W + "face_layers.json", "w") as f: json.dump(layers(), f)
    if n[0] % 30 == 0 and (os.path.exists(W + "face_quit") or time.time() - t0 > 600):
        unreal.unregister_slate_post_tick_callback(h); LL.close_level_sequence(); [EAL.delete_asset(a) for a in (SEQ, ANIM) if EAL.does_asset_exist(a)]; unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
