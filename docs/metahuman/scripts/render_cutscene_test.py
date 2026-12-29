"""Prove the cutscene flow: LevelSequence with a body AnimSequence on Body and a separate face AnimSequence on Face, rendered to PNG.
Env: VMH_BP, VMH_BODY, VMH_HEAD, VMH_OUT, VMH_WARMUP."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))).replace(os.sep, "/")
import sys, os, unreal, importlib
sys.path.insert(0, ROOT + "/docs/metahuman/scripts" if "__file__" not in globals() else os.path.dirname(os.path.abspath(__file__)))
import vmh_lib, make_actor_bp; importlib.reload(vmh_lib); importlib.reload(make_actor_bp); from vmh_lib import *
g="/Game/MetaHumans/VidMH_Geo/VidMH_"; BODY=os.environ.get("VMH_BODY",g+"Body"); HEAD=os.environ.get("VMH_HEAD",g+"Head"); BP=os.environ.get("VMH_BP","/Game/MetaHumans/BP_VidMH")
OUTD=os.environ.get("VMH_OUT",ROOT + "/docs/metahuman/renders/cutscene"); WARM=float(os.environ.get("VMH_WARMUP","20")); st={}
HOLD=10   # frames per pose
FACE=[("neutral",{}),("jawOpen",{"jawOpen":1}),("eyeBlinkLeft",{"eyeBlinkLeft":1}),("mouthSmileLeft",{"mouthSmileLeft":1}),("combo",{"jawOpen":.5,"eyeBlinkLeft":1,"mouthSmileLeft":.9,"mouthSmileRight":.9}),
 ("jawOpen_mouthClose",{"jawOpen":1,"mouthClose":1}),("browInnerUp",{"browInnerUp":1}),("lookCharLeft",{"eyeLookOutLeft":1,"eyeLookInRight":1}),("mouthPucker",{"mouthPucker":1}),
 ("arm_left_up",{"arm":1,"jawOpen":.5})]
def hold(rows):
    ks={}
    for c in set(k for r in rows for k in r):
        ks[c]=[(x/30.0,r.get(c,0.0)) for i,r in enumerate(rows) for x in (i*HOLD,i*HOLD+HOLD-1)]
    return ks
def setup():
    body=unreal.load_asset(BODY); head=unreal.load_asset(HEAD); n=len(FACE)*HOLD
    fr=[];br=[]
    for _,w in FACE:
        r=arkit_to_ctrl({k:v for k,v in w.items() if k not in("b","arm") and not k.startswith("Head")})
        if any(k.startswith("Head") for k in w): r.update({k:v for k,v in w.items() if k.startswith("Head")}); r["HeadControlSwitch"]=1.0
        fr.append(r); br.append({w["b"]:25.0,"HeadControlSwitch":1.0} if "b" in w else {})
    fs=new_sequence("/Game/Anim/AS_FaceCut",FACE_SKEL,n,30,head); set_curves(fs,hold(fr)); EAL.save_loaded_asset(fs,False)
    bs=new_sequence("/Game/Anim/AS_BodyCut",BODY_SKEL,n,30,body); set_curves(bs,hold(br))
    mod=unreal.SkeletonModifier(); mod.set_skeletal_mesh(body); c=bs.controller; c.open_bracket(unreal.Text("bones"),False)
    for b in mod.get_all_bone_names():
        t=mod.get_bone_transform(b,False); q=[]; 
        for i in range(n+1):
            r=t.rotation
            if str(b)=="upperarm_l" and i>=n-HOLD: r=r*unreal.Rotator(pitch=0,yaw=60,roll=0).quaternion()
            q.append(r)
        c.add_bone_curve(b,False); c.set_bone_track_keys(b,[t.translation]*(n+1),q,[t.scale3d]*(n+1),False)
    c.close_bracket(False); EAL.save_loaded_asset(bs,False)
    make_actor_bp.make_bp(BP,BODY,HEAD); stage()
    a=unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(unreal.load_class(None,f"{BP}.{BP.split('/')[-1]}_C"),unreal.Vector(0,0,0))
    comps={c.get_name():c for c in a.get_components_by_class(unreal.SkeletalMeshComponent)}; st.update(comps); unreal.log(f"VMH comps {list(comps)}")
    P="/Game/Anim/LS_CutTest"
    if EAL.does_asset_exist(P): EAL.delete_asset(P)
    ls=unreal.AssetToolsHelpers.get_asset_tools().create_asset("LS_CutTest","/Game/Anim",unreal.LevelSequence,unreal.LevelSequenceFactoryNew())
    ls.set_display_rate(unreal.FrameRate(30,1)); ls.set_playback_start(0); ls.set_playback_end(n)
    ab=ls.add_possessable(a)
    for name,anim in (("Body",bs),("Face",fs)):
        cb=ls.add_possessable(comps[name]); cb.set_parent(ab); tr=cb.add_track(unreal.MovieSceneSkeletalAnimationTrack); se=tr.add_section(); se.set_range(0,n)
        p=se.get_editor_property("params"); p.set_editor_property("animation",anim); p.set_editor_property("force_custom_mode",True); se.set_editor_property("params",p)
    EAL.save_loaded_asset(ls,False); unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(ls); st["ls"]=ls
    st["cam"]=Cam(fov=30); st["actor"]=a; realtime()
def shot(i,n):
    a=st["actor"]; st.update({c.get_name():c for c in a.get_components_by_class(unreal.SkeletalMeshComponent)})
    c=st["Face"]; h=c.get_socket_location("head"); rel=lambda k,b: st[k].get_socket_transform(b,unreal.RelativeTransformSpace.RTS_COMPONENT)
    pi=c.get_post_process_instance(); j=rel("Face","FACIAL_C_Jaw"); hf=rel("Face","head").rotation.rotator(); hb=rel("Body","head").rotation.rotator()
    R=lambda r:(round(r.pitch,2),round(r.yaw,2),round(r.roll,2))
    unreal.log(f"VMH pose {n} t={L.get_current_time()} mode={c.get_animation_mode()} ai={c.get_anim_instance()} pi={pi.get_class().get_name() if pi else None} jawrot={R(j.rotation.rotator())} faceHead={R(hf)} bodyHead={R(hb)} ppJawCurve={pi.get_curve_value('CTRL_expressions_jawOpen') if pi else None} handL={[round(x,1) for x in rel('Body','hand_l').translation.to_tuple()]}")
    if n.startswith("arm") : st["cam"].look((330,0,95),(0,0,85))
    else: st["cam"].look((85,0,150),(4,0,147))
    st["cam"].shot(os.path.join(OUTD,f"{i:02d}_{n}.png"))
def goto(f):
    # offscreen no viewport is realtime, so components never tick; a refresh makes Sequencer rebuild its anim instances and force one evaluation
    L.set_current_time(f); L.refresh_current_level_sequence()
steps=[(5,setup),(WARM,lambda:None)]
L=unreal.LevelSequenceEditorBlueprintLibrary
for i,(n,_) in enumerate(FACE):
    steps+=[(0.2,lambda i=i: goto(i*HOLD+4)),(0.4,lambda i=i: goto(i*HOLD+6)),(0.2,lambda i=i: goto(i*HOLD+6)),(0.7,lambda i=i,n=n: shot(i,n))]
_r=Runner(steps)
