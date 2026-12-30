# Copyright 2026 Leon Boussen. All Rights Reserved.
"""End-to-end check inside the editor: takes -> AnimSequences -> level + cutscene -> rendered stills.
Run through tools\\demo.bat BODY.vmtake.json [FACE.vmtake.json]. Body is built and saved first, then the face layer is added."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import json, os, sys, unreal
OUT = ROOT + "/renders"; F = "/Game/Mocap"; MAP = "/Game/Mocap/L_Studio"
body_take = os.environ["VM_BODY"]; face_take = os.environ.get("VM_FACE", "")
lib = unreal.MangoMotionEditorLibrary; eal = unreal.EditorAssetLibrary
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem); eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
os.makedirs(OUT, exist_ok=True)
SKB = unreal.load_asset("/Game/MetaHumans/VidMH_Geo/VidMH_Body"); SKF = unreal.load_asset("/Game/MetaHumans/VidMH_Geo/VidMH_Head")
MANNY = unreal.load_asset("/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple")

def need(x, what):
    if not x: raise RuntimeError("FAILED: " + what)
    return x

def setup():
    if eal.does_asset_exist(MAP): les.load_level(MAP)
    else: need(les.new_level_from_template(MAP, "/Engine/Maps/Templates/Template_Default"), "new level")
    def actor(label, cls, loc, rot=unreal.Rotator(0, 0, 0)):
        for a in eas.get_all_level_actors():
            if a.get_actor_label() == label: return a
        a = eas.spawn_actor_from_class(cls, loc, rot); a.set_actor_label(label); return a
    mh = actor("Performer_MetaHuman", unreal.MangoMotionPerformer, unreal.Vector(0, -100, 0))
    mh.set_editor_property("body_mesh", SKB); mh.set_editor_property("face_mesh", SKF)
    mn = actor("Performer_Manny", unreal.MangoMotionPerformer, unreal.Vector(0, 100, 0))
    mn.set_editor_property("face_mesh", None); mn.set_editor_property("body_mesh", MANNY)
    key = actor("Key_Light", unreal.RectLight, unreal.Vector(350, 120, 260))
    key.set_actor_rotation(unreal.MathLibrary.find_look_at_rotation(key.get_actor_location(), unreal.Vector(0, 0, 130)), False)
    lc = key.get_component_by_class(unreal.RectLightComponent); lc.set_intensity(60); lc.set_editor_property("source_width", 200); lc.set_editor_property("source_height", 200); lc.set_attenuation_radius(2000)
    a_mh = need(lib.import_take(body_take, SKB, F, "AS_Demo_Body"), "body bake MetaHuman")
    a_mn = need(lib.import_take(body_take, MANNY, F, "AS_Demo_Body_Manny"), "body bake Manny")
    seq = need(lib.build_cutscene(F, "LS_Demo", mh, a_mh), "cutscene")
    need(lib.set_body_layer(seq, mn, a_mn), "second character")
    if face_take:
        a_f = need(lib.import_take(face_take, SKF, F, "AS_Demo_Face"), "face bake")
        need(lib.set_face_layer(seq, mh, a_f), "face layer"); eal.save_loaded_asset(a_f)
    for a in (a_mh, a_mn, seq): eal.save_loaded_asset(a)
    les.save_current_level()
    unreal.log("DEMO bindings: " + ", ".join(str(b.get_display_name()) for b in seq.get_bindings()))
    return seq, mh, mn

seq, mh, mn = setup()
unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(seq)
end = seq.get_playback_end()
face_len = min(end, 300)
shots = [(int(end * k / 7), "body") for k in range(1, 7)] + ([(int(face_len * k / 7), "face") for k in range(1, 7)] if face_take else [])
world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, 0, 0)); cc = cap.capture_component2d
rt = unreal.RenderingLibrary.create_render_target2d(world, 960, 720, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
cc.set_editor_property("texture_target", rt); cc.set_editor_property("capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
cc.set_editor_property("capture_every_frame", False); cc.set_editor_property("capture_on_movement", False)
state = {"i": 0, "wait": 200}

def tick(dt):
    try:
        s = state; s["wait"] -= 1
        if s["wait"] > 0: return
        if s["i"] >= len(shots):
            unreal.unregister_slate_post_tick_callback(h); eas.destroy_actor(cap); unreal.log("DEMO DONE"); unreal.SystemLibrary.quit_editor(); return
        frame, kind = shots[s["i"]]
        if not s.get("set"):
            unreal.LevelSequenceEditorBlueprintLibrary.set_current_time(frame); unreal.LevelSequenceEditorBlueprintLibrary.refresh_current_level_sequence()
            s["set"] = True; s["wait"] = 15; return
        mh.refresh_pose(); mn.refresh_pose()     # offscreen editors do not tick
        if kind == "body":
            p = mh.body.get_socket_location("pelvis"); target = unreal.Vector(p.x, p.y + 100, 95); eye = target + unreal.Vector(430, 60, 40); cc.set_editor_property("fov_angle", 50)
        else:
            target = mh.face.get_socket_location("head") + unreal.Vector(0, 0, 8); eye = target + mh.face.get_socket_transform("head").transform_direction(unreal.Vector(0, 0, 0)) + unreal.Vector(75, 0, 0); cc.set_editor_property("fov_angle", 30)
        cap.set_actor_location_and_rotation(eye, unreal.MathLibrary.find_look_at_rotation(eye, target), False, False)
        for _ in range(3): cc.capture_scene()
        unreal.RenderingLibrary.export_render_target(world, rt, OUT, f"{kind}_{frame:04d}.png")
        s["i"] += 1; s["set"] = False; s["wait"] = 3
    except Exception as e:
        unreal.log_error(f"DEMO FAILED {e}"); unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
