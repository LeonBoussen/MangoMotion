# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Live record and stop through the editor subsystem, with a video as source. Then keeps the editor open for chain_check.py."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import os, unreal
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/Mocap/L_Studio")
T = unreal.get_editor_subsystem(unreal.MangoMotionTrackerSubsystem); mh = [a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors() if a.get_actor_label() == "Performer_MetaHuman"][0]
unreal.MangoMotionEditorLibrary.ensure_live_link_source(); mh.set_live_preview(True); st = {"t": 0.0, "s": 0, "z": []}
FLAG = ROOT + "/_scratch/chain_done"
if os.path.exists(FLAG) and not os.environ.get('VM_LIVE_ONLY'): os.remove(FLAG)
def tick(dt):
    st["t"] += dt; t = st["t"]
    if st["s"] == 0 and t > 1 : unreal.log(f"CHAIN start={T.start_live('body', ROOT + '/media/clips/sands.webm', True, 'ChainLive')}"); st["s"] = 1; st["t"] = 0
    elif st["s"] == 1:
        z = mh.body.get_socket_location("head").z; st["z"].append(z)
        if len(st["z"]) % 150 == 5:
            hd = mh.body.get_socket_location("hand_r"); L = unreal.LiveLinkBlueprintLibrary
            unreal.log(f"CHAIN HAND t={t:.1f} hand=({hd.x:.0f},{hd.y:.0f},{hd.z:.0f}) subjects={[str(k.subject_name.get_editor_property('name')) for k in L.get_live_link_subjects(True, True)]} running={T.is_running()} {T.get_status()}")
        if t > 11: unreal.log(f"CHAIN live={T.is_live()} status={T.get_status()} anim={mh.body.get_anim_instance()} ticks={len(st['z'])} world={unreal.GameplayStatics.get_time_seconds(unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()):.1f} head_z {min(st['z']):.0f}..{max(st['z']):.0f}"); T.stop(); st["s"] = 2; st["t"] = 0
    elif st["s"] == 2 and not T.is_running(): unreal.log(f"CHAIN stopped after {t:.1f}s status={T.get_status()} files={list(T.get_last_take_files())}"); mh.set_live_preview(False); st["s"] = 3; st["t"] = 0; open(ROOT + "/_scratch/live_done", "w").close()
    elif st["s"] == 3 and (os.path.exists(FLAG) or t > 70): unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
