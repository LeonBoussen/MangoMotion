# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Exports animations as FBX, imports the files again as new assets and compares every bone. Also face curves against the take.
Run through tools\\export_check.bat after tools\\studio_check.bat. Read the EXPORT lines in MocapStudio\\Saved\\Logs\\export.log. Saves nothing in the project."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import json, time, unreal
OUT = ROOT + "/_scratch/unreal/export"; TMP = "/Game/Mocap/Test/FbxBack"
LIB = unreal.MangoMotionEditorLibrary; X = unreal.AnimPoseExtensions; A = unreal.AnimationLibrary; W = unreal.AnimPoseSpaces.WORLD


def bring_in(path, name, skeleton):
    o = unreal.FbxImportUI(); o.set_editor_property("automated_import_should_detect_type", False)
    o.set_editor_property("import_materials", False); o.set_editor_property("import_textures", False); o.set_editor_property("import_animations", True)
    o.set_editor_property("skeleton", skeleton); o.set_editor_property("import_mesh", skeleton is None)
    o.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_ANIMATION if skeleton else unreal.FBXImportType.FBXIT_SKELETAL_MESH)
    d = o.get_editor_property("anim_sequence_import_data"); d.set_editor_property("import_bone_tracks", True); d.set_editor_property("import_custom_attribute", True)
    t = unreal.AssetImportTask()
    for k, v in dict(filename=path, destination_path=TMP + "/" + name, destination_name=name, automated=True, replace_existing=True, save=False, options=o, factory=unreal.FbxFactory()).items(): t.set_editor_property(k, v)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    reg = unreal.AssetRegistryHelpers.get_asset_registry().get_assets_by_path(TMP + "/" + name, True)
    found = [a.get_asset() for a in reg]; unreal.log(f"EXPORT imported {[f'{type(a).__name__} {a.get_name()}' for a in found]}")
    return next(a for a in found if isinstance(a, unreal.AnimSequence))


def pose(anim, t):
    o = unreal.AnimPoseEvaluationOptions(); o.set_editor_property("evaluation_type", unreal.AnimDataEvalType.RAW); return X.get_anim_pose_at_time(anim, t, o)


def compare(path):
    a = unreal.load_asset(path); f = f"{OUT}/back_{a.get_name()}.fbx"; assert LIB.export_fbx(a, f)
    b = bring_in(f, a.get_name(), None); la, lb = a.get_play_length(), b.get_play_length(); wp = wr = 0; wn = ""; twist = 0
    for i in range(41):
        t = la * i / 40; pa, pb = pose(a, t), pose(b, min(t, lb)); names = {str(n) for n in X.get_bone_names(pb)}
        for n in X.get_bone_names(pa):
            if str(n) not in names: continue
            x, y = X.get_bone_pose(pa, n, W), X.get_bone_pose(pb, n, W)
            dp = x.translation.distance(y.translation); q = x.rotation.inversed() * y.rotation; dr = q.get_angle() * 57.2958; dr = min(dr, 360 - dr)
            if "twist" in str(n) or "forearm" in str(n) or "wrist" in str(n) or "Half" in str(n): twist = max(twist, dr); continue
            if dp > wp: wp, wn = dp, str(n)
            wr = max(wr, dr)
    unreal.log(f"EXPORT {'ok  ' if wp < .1 and wr < .5 and abs(la - lb) < .04 else 'FAIL'} {a.get_name()} length {la:.2f}/{lb:.2f} s, {len(names)} bones, worst position {wp:.4f} cm ({wn}), worst rotation {wr:.3f} deg, forearm roll added up to {twist:.0f} deg")


def face():
    a = unreal.load_asset("/Game/Mocap/Test/AS_Check_face"); f = OUT + "/back_face.fbx"; assert LIB.export_fbx(a, f)
    before = a.get_editor_property("skeleton"); b = bring_in(f, "face", before); take = json.load(open(LIB.find_take_file(a)))
    have = {str(n) for n in A.get_animation_curve_names(b, unreal.RawCurveTrackTypes.RCT_FLOAT)}; miss = [c for k, c in enumerate(take["curves"]) if c not in have and any(abs(fr["w"][k]) > 1e-4 for fr in take["frames"])]   # the importer drops all-zero curves
    worst = 0
    for k, c in enumerate(take["curves"]):
        if c in have:
            ts, vs = A.get_float_keys(b, c)
            for t, v in zip(ts, vs): worst = max(worst, abs(v - take["frames"][min(len(take["frames"]) - 1, round(t * take["fps"]))]["w"][k]))
    unreal.log(f"EXPORT {'ok  ' if not miss and worst < .002 else 'FAIL'} face curves {len(have)}, missing {miss}, worst difference {worst:.4f}")


n = [0]; jobs = [lambda: compare("/Game/Mocap/Test/AS_Check_body"), lambda: compare("/Game/Mocap/AS_Demo_Body_Manny"), face]; busy = []; t0 = time.time()
def tick(dt):
    n[0] += 1
    if n[0] < 60 or busy: return
    if jobs and time.time() - t0 < 400:
        busy.append(1)
        try: jobs.pop(0)()
        except Exception as e: unreal.log_error(f"EXPORT FAIL {e!r}")
        busy.clear(); return
    unreal.log("EXPORT DONE"); unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
