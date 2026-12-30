# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Films a character with 4 fixed virtual cameras and writes the exact joint positions and camera data. Frames go to _scratch/gt."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import json, math, os, unreal
F = "/Game/Mocap/GT"; OUT = ROOT + "/_scratch/gt"; TK = ROOT + "/media/takes/"; W, H = 1280, 720
JOBS = [("steps", "step_demo_body", 100), ("dance", "two_step_body", 184), ("signing", "asl_lightning_body", 240), ("walk", "sands_body", 240)]
CAMS = [(15, 330, 150, 66), (100, 350, 110, 72), (195, 380, 190, 64), (-65, 340, 135, 70)]      # angle, distance, height, horizontal fov
lib = unreal.MangoMotionEditorLibrary; eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem); L = unreal.LevelSequenceEditorBlueprintLibrary
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/Mocap/L_Studio")
A = {a.get_actor_label(): a for a in eas.get_all_level_actors()}; mh = A["Performer_MetaHuman"]; eas.destroy_actor(A["Performer_Manny"])
SK = unreal.load_asset("/Game/MetaHumans/VidMH_Geo/VidMH_Body"); seqs = [lib.build_cutscene(F, "LS_" + n, mh, lib.import_take(TK + t + ".vmtake.json", SK, F, "AS_" + n)) for n, t, _ in JOBS]
BONES = ["pelvis", "spine_01", "spine_03", "spine_05", "neck_01", "neck_02", "head"] + [b + s for s in ("_l", "_r") for b in ["clavicle", "upperarm", "lowerarm", "hand", "thigh", "calf", "foot", "ball"] + [f"{f}_0{i}" for f in ("thumb", "index", "middle", "ring", "pinky") for i in (1, 2, 3)]]
FACE = ["FACIAL_L_Eye", "FACIAL_R_Eye"]
world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); caps = []
for i in range(4):
    c = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector()); k = c.capture_component2d; rt = unreal.RenderingLibrary.create_render_target2d(world, W, H, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
    for p, v in (("texture_target", rt), ("capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR), ("capture_every_frame", False), ("capture_on_movement", False), ("always_persist_rendering_state", False), ("fov_angle", CAMS[i][3])): k.set_editor_property(p, v)
    caps.append((c, k, rt))
st = {"j": -1, "f": 0, "p": 0, "w": 150, "T": None}
def aim(n):
    pts = []
    for f in range(0, n, 10): L.set_current_time(f); L.refresh_current_level_sequence(); mh.refresh_pose(); p = mh.body.get_socket_location("pelvis"); pts.append((p.x, p.y))
    cx = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2; cy = (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2; r = max(math.hypot(p[0] - cx, p[1] - cy) for p in pts); out = []
    for i, (ang, d, z, fov) in enumerate(CAMS):
        a = math.radians(ang); d += min(r, 250) * .8; e = unreal.Vector(cx + d * math.cos(a), cy + d * math.sin(a), z); rot = unreal.MathLibrary.find_look_at_rotation(e, unreal.Vector(cx, cy, 88)); caps[i][0].set_actor_location_and_rotation(e, rot, False, False)
        X, Y, Z = (unreal.MathLibrary.get_forward_vector(rot), unreal.MathLibrary.get_right_vector(rot), unreal.MathLibrary.get_up_vector(rot)); R = [[Y.x, Y.y, Y.z], [-Z.x, -Z.y, -Z.z], [X.x, X.y, X.z]]
        out.append({"id": f"cam{i+1}", "width": W, "height": H, "f": W / 2 / math.tan(math.radians(fov / 2)), "cx": W / 2, "cy": H / 2, "k1": 0.0, "R": sum(R, []), "t": [-(q[0] * e.x + q[1] * e.y + q[2] * e.z) for q in R], "position": [e.x, e.y, e.z]})
    unreal.log(f"GT radius {r:.0f}"); return out
v = lambda p: [round(p.x, 3), round(p.y, 3), round(p.z, 3)]
def tick(dt):
    try:
        if st["w"] > 0: st["w"] -= 1; return
        if st["j"] >= 0 and st["f"] >= JOBS[st["j"]][2]: json.dump(st["T"], open(f"{OUT}/{JOBS[st['j']][0]}/truth.json", "w"))
        if st["j"] < 0 or st["f"] >= JOBS[st["j"]][2]:
            st["j"] += 1; st.update(f=0, p=0, T=None)
            if st["j"] >= len(JOBS): unreal.unregister_slate_post_tick_callback(h); unreal.log("GT DONE"); unreal.SystemLibrary.quit_editor(); return
            L.open_level_sequence(seqs[st["j"]]); st["w"] = 60; [os.makedirs(f"{OUT}/{JOBS[st['j']][0]}/cam{i+1}", exist_ok=True) for i in range(4)]; return
        n, _, N = JOBS[st["j"]]
        if st["T"] is None: st["T"] = {"clip": n, "fps": 30.0, "units": "cm, Unreal axes (X forward, Y right, Z up)", "cameras": aim(N), "bones": BONES + FACE, "frames": []}
        if st["p"] == 0: L.set_current_time(st["f"]); L.refresh_current_level_sequence(); st["p"] = 1; return
        mh.refresh_pose(); q = mh.body.get_socket_rotation("head"); st["T"]["frames"].append({"p": [v(mh.body.get_socket_location(b)) for b in BONES] + [v(mh.face.get_socket_location(b)) for b in FACE], "head_forward_quat": [getattr(q.quaternion(), a) for a in "xyzw"]})
        for i, (c, k, rt) in enumerate(caps): k.capture_scene(); unreal.RenderingLibrary.export_render_target(world, rt, f"{OUT}/{n}/cam{i+1}", f"{st['f']:04d}.png")
        st["f"] += 1; st["p"] = 0
    except Exception as e: unreal.log_error(f"GT FAILED {e}"); unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
