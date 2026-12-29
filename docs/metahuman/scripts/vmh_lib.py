"""Helpers for baking MetaHuman face/body AnimSequences from Python (UE 5.8). import vmh_lib"""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))).replace(os.sep, "/")
import unreal, json, os
MH="/MetaHumanCharacter"; EAL=unreal.EditorAssetLibrary
FACE_SKEL=MH+"/Face/Face_Archetype_Skeleton"; BODY_SKEL=MH+"/Female/Medium/NormalWeight/Body/metahuman_base_skel"
FACE_PP=MH+"/Face/ABP_Face_PostProcess"; BODY_PP=MH+"/Body/ABP_Body_PostProcess"
HERE=os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else ROOT + "/docs/metahuman/scripts"

def table(): return json.load(open(os.path.join(HERE,"..","arkit_to_ctrl_clean.json")))

def arkit_to_ctrl(w, t=None):
    """w: {arkitName: 0..1} -> {CTRL_expressions_*: value}. mouthClose follows ABP_MH_LiveLink: clamp(mouthClose/jawOpen)."""
    t=t or table(); o={}
    for k,v in w.items():
        if k=="mouthClose":
            j=w.get("jawOpen",0.0); v=min(1.0,v/j) if j>1e-3 else 0.0
        for c,m in t.get(k,{}).items(): o[c]=o.get(c,0.0)+v*m
    return {c:max(0.0,min(1.0,v)) for c,v in o.items()}

def anim_class(path): return unreal.load_class(None, f"{path}.{path.split('/')[-1]}_C")

def new_sequence(path, skeleton, frames, fps=30, mesh=None):
    if EAL.does_asset_exist(path):      # reuse in place: references from level sequences stay valid
        s=unreal.load_asset(path); s.controller.reset_model(False)
        return _init(s,frames,fps)
    f=unreal.AnimSequenceFactory(); f.set_editor_property("target_skeleton", unreal.load_asset(skeleton) if isinstance(skeleton,str) else skeleton)
    if mesh: f.set_editor_property("preview_skeletal_mesh", mesh)
    d,n=path.rsplit("/",1)
    s=unreal.AssetToolsHelpers.get_asset_tools().create_asset(n,d,unreal.AnimSequence,f)
    return _init(s,frames,fps)

def _init(s, frames, fps):
    c=s.controller
    c.open_bracket(unreal.Text("vmh"),False); c.set_frame_rate(unreal.FrameRate(fps,1),False); c.set_number_of_frames(unreal.FrameNumber(frames),False); c.close_bracket(False)
    return s

def set_curves(seq, curves):
    """curves: {name: [(time, value), ...]}"""
    AL=unreal.AnimationLibrary
    for n,k in curves.items():
        if not AL.does_curve_exist(seq,n,unreal.RawCurveTrackTypes.RCT_FLOAT): AL.add_curve(seq,n,unreal.RawCurveTrackTypes.RCT_FLOAT,False)
        AL.add_float_curve_keys(seq,n,[float(x[0]) for x in k],[float(x[1]) for x in k])

def spawn_mesh(mesh, loc=(0,0,0), rot=(0,0,0), pp=None):
    w=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    a=w.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(*loc), unreal.Rotator(pitch=rot[0],yaw=rot[1],roll=rot[2]))
    c=a.skeletal_mesh_component; c.set_skeletal_mesh_asset(mesh); c.set_update_animation_in_editor(True)
    c.set_editor_property("visibility_based_anim_tick_option",unreal.VisibilityBasedAnimTickOption.ALWAYS_TICK_POSE_AND_REFRESH_BONES)
    if pp: c.set_override_post_process_anim_bp(anim_class(pp),True)
    return a,c

def pose_at(c, seq, t):
    c.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
    c.set_animation(seq); c.stop(); c.set_position(t, False)      # override_animation_data alone keeps the old asset
    c.override_animation_data(seq, False, False, t, 0.0)          # this call ticks and refreshes the bones

def realtime():
    # the editor world only ticks animation while a level viewport is realtime AND visible: has no effect with -RenderOffscreen
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_set_viewport_realtime(True)

def stage():
    w=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for (p,y,i) in ((-25,-70,4.0),(-15,-120,3.0),(-40,90,1.5)):
        l=w.spawn_actor_from_class(unreal.DirectionalLight,unreal.Vector(0,0,300),unreal.Rotator(pitch=p,yaw=y,roll=0)); lc=l.get_component_by_class(unreal.DirectionalLightComponent)
        lc.set_mobility(unreal.ComponentMobility.MOVABLE); lc.set_intensity(i)

class Cam:
    def __init__(s, w=900, h=900, fov=25):
        world=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); s.world=world
        s.a=unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(unreal.SceneCapture2D,unreal.Vector(0,0,0))
        s.c=s.a.capture_component2d; s.rt=unreal.RenderingLibrary.create_render_target2d(world,w,h,unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
        s.c.set_editor_property("texture_target",s.rt); s.c.set_editor_property("fov_angle",fov); s.c.set_editor_property("capture_every_frame",False)
        s.c.set_editor_property("capture_source",unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
        pp=s.c.get_editor_property("post_process_settings")
        for k,v in (("override_auto_exposure_method",True),("auto_exposure_method",unreal.AutoExposureMethod.AEM_MANUAL),("override_auto_exposure_apply_physical_camera_exposure",True),("auto_exposure_apply_physical_camera_exposure",False),("override_auto_exposure_bias",True),("auto_exposure_bias",0.0)):
            try: pp.set_editor_property(k,v)
            except Exception as e: unreal.log_warning(f"VMH pp {k} {e}")
        s.c.set_editor_property("post_process_settings",pp)
    def look(s, eye, at):
        e=unreal.Vector(*eye); s.a.set_actor_location_and_rotation(e, unreal.MathLibrary.find_look_at_rotation(e,unreal.Vector(*at)),False,False)
    def shot(s, path):
        s.c.capture_scene(); d,n=os.path.split(path); os.makedirs(d,exist_ok=True); unreal.RenderingLibrary.export_render_target(s.world,s.rt,d,n)
        unreal.log("VMH shot "+path)

class Runner:
    """Run (delay_seconds, function) steps on editor ticks, then quit."""
    def __init__(s, steps):
        import time; s.time=time; s.steps=steps; s.t=time.time(); s.h=unreal.register_slate_post_tick_callback(s.tick)
    def tick(s, dt):
        if s.time.time()-s.t < s.steps[0][0]: return
        d,f=s.steps.pop(0)
        try: f()
        except Exception:
            import traceback; unreal.log_error("VMH FAIL "+traceback.format_exc())
        s.t=s.time.time()
        if not s.steps:
            unreal.unregister_slate_post_tick_callback(s.h); unreal.log("VMH done"); unreal.SystemLibrary.quit_editor()
