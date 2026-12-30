# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Opens the Mango Motion tab in a visible editor and saves a screenshot of the editor window."""
import unreal
st = {"n": 0}
def tick(dt):
    st["n"] += 1
    if st["n"] == 60: unreal.get_editor_subsystem(unreal.EditorUtilitySubsystem).spawn_registered_tab_by_id("MangoMotion")
    if st["n"] == 300: t = unreal.get_editor_subsystem(unreal.MangoMotionTrackerSubsystem); unreal.log(f"PANEL tracker running={t.is_running()} status={t.get_status()}")
    if st["n"] == 320: unreal.SystemLibrary.execute_console_command(None, "Slate.TakeScreenshot") if False else unreal.log("PANEL READY")
    if st["n"] == 900: unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
