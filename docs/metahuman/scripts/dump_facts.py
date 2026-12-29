"""Dump skeletons, reference poses and the ARKit mapping. Env: VMH_OUT (output dir), VMH_MANNY (optional content path)."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))).replace(os.sep, "/")
import unreal, json, os, math
OUT = os.environ.get("VMH_OUT", ROOT + "/docs/metahuman")
MH = "/MetaHumanCharacter"

def xf(t):
    r = t.rotation; e = r.rotator()
    return {"loc":[round(v,5) for v in (t.translation.x,t.translation.y,t.translation.z)],
            "quat_xyzw":[round(v,7) for v in (r.x,r.y,r.z,r.w)],
            "rot_pitch_yaw_roll":[round(v,4) for v in (e.pitch,e.yaw,e.roll)],
            "scale":[round(v,5) for v in (t.scale3d.x,t.scale3d.y,t.scale3d.z)]}

def dump_mesh(path, out):
    mesh = unreal.load_asset(path)
    if not mesh:
        unreal.log_error("VMH no mesh " + path); return None
    skel = mesh.get_editor_property("skeleton")
    mod = unreal.SkeletonModifier(); mod.set_skeletal_mesh(mesh)
    names = [str(n) for n in mod.get_all_bone_names()]
    bones = []
    for i,n in enumerate(names):
        p = str(mod.get_parent_name(n))
        bones.append({"index":i,"name":n,"parent":p if p!="None" else None,
                      "component":xf(mod.get_bone_transform(n, True)),"local":xf(mod.get_bone_transform(n, False))})
    d = {"mesh":mesh.get_path_name(),"skeleton":skel.get_path_name() if skel else None,"units":"cm, UE left-handed Z up, quat xyzw",
         "bone_count":len(bones),"bones":bones}
    try: d["post_process_abp"] = str(mesh.get_editor_property("post_process_anim_blueprint"))
    except Exception as e: d["post_process_abp"] = "ERR "+str(e)
    try: d["morph_targets"] = len(mesh.get_all_morph_target_names())
    except Exception as e: pass
    try: d["asset_user_data"] = [x.get_path_name() for x in mesh.get_editor_property("asset_user_data") if x]
    except Exception as e: d["asset_user_data"] = "ERR "+str(e)
    json.dump(d, open(os.path.join(OUT,out),"w"), indent=1)
    unreal.log(f"VMH mesh {path} skel={d['skeleton']} bones={len(bones)} pp={d['post_process_abp']} morphs={d.get('morph_targets')} aud={d['asset_user_data']}")
    return d

def dump_arkit():
    pa = unreal.load_asset(MH+"/Face/ARKit/PA_MetaHuman_ARKit_Mapping"); seq = unreal.load_asset(MH+"/Face/ARKit/AS_MetaHuman_ARKit_Mapping")
    AL = unreal.AnimationLibrary
    poses = [str(n) for n in pa.get_pose_names()]
    curves = [str(c) for c in AL.get_animation_curve_names(seq, unreal.RawCurveTrackTypes.RCT_FLOAT)]
    nk = AL.get_num_keys(seq); nf = AL.get_num_frames(seq); ln = seq.get_play_length()
    raw = {c: AL.get_float_keys(seq, c) for c in curves}
    samples = []
    for i in range(nk):
        t = AL.get_time_at_frame(seq, i)
        w = {c: round(AL.get_float_value_at_time(seq, c, t),6) for c in curves} if hasattr(AL,"get_float_value_at_time") else None
        samples.append(w)
    if samples and samples[0] is None:
        def ev(ts,vs,t):
            if not ts: return 0.0
            if t<=ts[0]: return vs[0]
            for a in range(1,len(ts)):
                if t<=ts[a]+1e-6:
                    f=(t-ts[a-1])/max(ts[a]-ts[a-1],1e-9); return vs[a-1]+f*(vs[a]-vs[a-1])
            return vs[-1]
        samples=[{c: round(ev(list(raw[c][0]),list(raw[c][1]),AL.get_time_at_frame(seq,i)),6) for c in curves} for i in range(nk)]
    d={"pose_asset":pa.get_path_name(),"anim_sequence":seq.get_path_name(),"additive":str(pa.get_editor_property("additive_pose")) if True else "",
       "base_pose":str(pa.get_base_pose_name()),"poses":poses,"num_keys":nk,"num_frames":nf,"length":ln,"seq_curves":curves,
       "samples_nonzero":[{k:v for k,v in s.items() if abs(v)>1e-5} for s in samples]}
    json.dump(d, open(os.path.join(OUT,"_arkit_raw.json"),"w"), indent=1)
    for a in (pa, seq):
        t = unreal.AssetExportTask(); t.object=a; t.filename=os.path.join(OUT,"_"+a.get_name()+".t3d"); t.automated=True; t.prompt=False; t.replace_identical=True
        t.exporter = unreal.ObjectExporterT3D()
        unreal.log("VMH export %s %s"%(a.get_name(), unreal.Exporter.run_asset_export_task(t)))
    unreal.log(f"VMH arkit poses={len(poses)} keys={nk} curves={len(curves)}")

def main():
    for fn in (lambda: dump_mesh(MH+"/Body/IdentityTemplate/SKM_Body","body_refpose.json"),
               lambda: dump_mesh(MH+"/Face/SKM_Face","face_refpose.json"),
               dump_arkit,
               lambda: dump_mesh(os.environ.get("VMH_MANNY","/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple"),"manny_refpose.json")):
        try: fn()
        except Exception as e:
            import traceback; unreal.log_error("VMH FAIL "+traceback.format_exc())
main()
