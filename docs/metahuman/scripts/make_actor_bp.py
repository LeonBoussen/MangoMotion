"""Create an Actor Blueprint with Body + Face skeletal mesh components (Face attached to Body), usable in Sequencer.
Env: VMH_BODY, VMH_HEAD (mesh paths), VMH_BP (target path). Import make_bp() or run as script."""
import unreal, os
def _pp(p): return unreal.load_class(None,f"{p}.{p.split('/')[-1]}_C")
def make_bp(path, body, head):
    E=unreal.EditorAssetLibrary
    if E.does_asset_exist(path): return unreal.load_asset(path)     # delete it yourself first to rebuild (needs an editor restart)
    d,n=path.rsplit("/",1); f=unreal.BlueprintFactory(); f.set_editor_property("parent_class",unreal.Actor)
    bp=unreal.AssetToolsHelpers.get_asset_tools().create_asset(n,d,unreal.Blueprint,f)
    S=unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem); L=unreal.SubobjectDataBlueprintFunctionLibrary
    root=S.k2_gather_subobject_data_for_blueprint(bp)[0]
    def add(parent,cls,name):
        h,why=S.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=parent,new_class=cls,blueprint_context=bp)); assert L.is_handle_valid(h), str(why)
        S.rename_subobject(h,unreal.Text(name)); return h, L.get_object(L.get_data(h))
    hr,_=add(root,unreal.SceneComponent,"Root")
    hb,cb=add(hr,unreal.SkeletalMeshComponent,"Body"); hf,cf=add(hb,unreal.SkeletalMeshComponent,"Face")
    cb.set_editor_property("relative_rotation",unreal.Rotator(pitch=0,yaw=-90,roll=0))   # meshes face +Y, actor faces +X
    for c,m,pp in ((cb,body,"/MetaHumanCharacter/Body/ABP_Body_PostProcess"),(cf,head,"/MetaHumanCharacter/Face/ABP_Face_PostProcess")):
        mesh=unreal.load_asset(m); c.set_editor_property("skeletal_mesh_asset",mesh)
        if not mesh.get_editor_property("post_process_anim_blueprint"):   # engine archetype meshes: override on the component, never edit engine assets
            c.set_override_post_process_anim_bp(_pp(pp),False)
        c.set_editor_property("visibility_based_anim_tick_option",unreal.VisibilityBasedAnimTickOption.ALWAYS_TICK_POSE_AND_REFRESH_BONES)
    # no anim class on Face: Sequencer plays an animation track into an AnimBP only through a Slot node, and ABP_Face has none.
    # Following the body is done by ABP_Face_PostProcess (CopyPoseFromMesh from the attach parent).
    unreal.BlueprintEditorLibrary.compile_blueprint(bp); E.save_loaded_asset(bp,False); return bp
if __name__=="__main__":
    g="/Game/MetaHumans/VidMH_Geo/VidMH_"
    unreal.log("VMH bp "+str(make_bp(os.environ.get("VMH_BP","/Game/MetaHumans/BP_VidMH"),os.environ.get("VMH_BODY",g+"Body"),os.environ.get("VMH_HEAD",g+"Head"))))
