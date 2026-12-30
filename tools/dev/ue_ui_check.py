# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Opens the Mango Motion tab on the fake tracker in a visible editor. Quits when _scratch/unreal/ui_done is newer than the start, or after 15 minutes."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import os, time, unreal
FLAG = ROOT + "/_scratch/unreal/ui_done"; SET = unreal.get_default_object(unreal.MangoMotionSettings); n = [0]; t0 = time.time()
if not os.environ.get("VM_REAL"): SET.set_editor_property("tracker_home", ROOT + "/_scratch/unreal/faketracker")
SET.set_editor_property("phone_network_address", "127.0.0.1")
SET.set_editor_property("takes_directory", ROOT + "/_scratch/unreal/takes_ui")
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/Mocap/L_Studio")
def done(): return time.time() - t0 > 900 or (os.path.exists(FLAG) and os.path.getmtime(FLAG) > t0)
def tick(dt):
    n[0] += 1
    if n[0] == 60: unreal.get_editor_subsystem(unreal.EditorUtilitySubsystem).spawn_registered_tab_by_id("MangoMotion"); unreal.log("UI READY")
    if n[0] % 60 == 0 and done(): unreal.LevelSequenceEditorBlueprintLibrary.close_level_sequence(); unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
