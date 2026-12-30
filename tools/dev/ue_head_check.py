# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Measures whether the face mesh stays on the body while a cutscene with travel plays."""
import unreal
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/Mocap/L_Studio"); seq = unreal.load_asset("/Game/Mocap/LS_Demo")
mh = [a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors() if a.get_actor_label() == "Performer_MetaHuman"][0]
L = unreal.LevelSequenceEditorBlueprintLibrary; L.open_level_sequence(seq); end = seq.get_playback_end(); st = {"n": 0}; worst = [0.0]
def rep(tag):
    b, f = mh.body.get_socket_location("head"), mh.face.get_socket_location("head"); p = mh.body.get_socket_location("pelvis"); fp = mh.face.get_socket_location("pelvis")
    unreal.log(f"HEAD {tag} frame={L.get_current_time()} gap={(b - f).length():.1f} pelvisgap={(p - fp).length():.1f} body=({b.x:.0f},{b.y:.0f},{b.z:.0f}) face=({f.x:.0f},{f.y:.0f},{f.z:.0f})")
def tick(dt):
    n = st["n"] - 60; st["n"] += 1; k = n // 20
    if n < 0: return      # let meshes finish loading
    if k < 6:
        if n % 20 == 0: L.set_current_time(int(end * (k + 1) / 7))
        if n % 20 == 5: rep("set")
        if n % 20 == 6: mh.refresh_pose()
        if n % 20 == 12: rep("refreshed")
    elif n == 125: L.set_current_time(0); L.play()
    elif 140 < n < 400 and n % 40 == 0: rep("play")
    elif n >= 400: unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
