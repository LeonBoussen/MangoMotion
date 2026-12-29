"""Create a rigged MetaHuman Character WITHOUT Epic login and export matching, animatable head/body meshes.
The rig comes from the archetype .dna files that ship with the engine, imported "as whole rig".
Env: VMH_NAME (VidMH), VMH_DIR (/Game/MetaHumans), VMH_PRESET (e.g. Ada: look of a preset, but a preset has no face rig without login)
Result: DIR/NAME (MetaHumanCharacter), DIR/NAME_Geo/NAME_{Head,Body}, DIR/NAME_DNA/NAME_{Head,Body}. Import run(), or run as script."""
import unreal, os, traceback
def log(m): unreal.log("VMH "+str(m))
def run(NAME="VidMH", DIR="/Game/MetaHumans", PRESET=""):
    S=unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); EAL=unreal.EditorAssetLibrary; X=unreal.MetaHumanCharacterExportBlueprintLibrary
    path=f"{DIR}/{NAME}"; GEO=f"{DIR}/{NAME}_Geo"; DNA=f"{DIR}/{NAME}_DNA"
    if EAL.does_asset_exist(path): ch=unreal.load_asset(path)
    elif PRESET: ch=EAL.duplicate_asset(f"/MetaHumanCharacter/Optional/Presets/{PRESET}",path)
    else: ch=unreal.AssetToolsHelpers.get_asset_tools().create_asset(NAME,DIR,unreal.MetaHumanCharacter,unreal.new_object(unreal.MetaHumanCharacterFactoryNew))
    assert S.try_add_object_to_edit(ch)
    try:
        if not PRESET:
            d=unreal.PluginBlueprintLibrary.get_plugin_content_dir("MetaHumanCoreTech")+"/ArchetypeDNA/"
            log(f"body rig: {S.import_body_whole_rig(ch,d+'SKM_Body.dna',d+'SKM_Face.dna')}")
            q=unreal.ImportFromDNAParams(); q.import_whole_rig=True; log(f"face rig: {S.import_from_face_dna(ch,d+'SKM_Face.dna',q)}")   # this one marks it Rigged
        log(f"can_build={S.can_build_meta_human(ch,True)} (False is expected until texture sources are downloaded)")
        p=unreal.MetaHumanGeometryExportParams(); p.project_path=GEO; p.head_skeletal_mesh=True; p.body_skeletal_mesh=True; p.full_body_skeletal_mesh=False; p.overwrite_existing_assets=True
        X.export_geometry(ch,p)
        q=unreal.MetaHumanDNAExportParams(); q.project_path=DNA; q.external_path=""; q.dna_head=True; q.dna_body=True; q.overwrite_existing_assets=True
        X.export_dna(ch,q)
        # export_geometry leaves the DNA reference empty and no post process ABP; without both RigLogic does nothing
        for part,pp in (("Head","/MetaHumanCharacter/Face/ABP_Face_PostProcess"),("Body","/MetaHumanCharacter/Body/ABP_Body_PostProcess")):
            m=unreal.load_asset(f"{GEO}/{NAME}_{part}"); dna=f"{DNA}/{NAME}_{part}"; dna=unreal.load_asset(dna) if EAL.does_asset_exist(dna) else None
            m.modify(True); m.set_editor_property("post_process_anim_blueprint",unreal.load_class(None,pp+"."+pp.split("/")[-1]+"_C"))
            for u in m.get_editor_property("asset_user_data"):
                if isinstance(u,unreal.DNAAssetUserData) and dna: u.set_editor_property("dna_asset",dna)
            EAL.save_loaded_asset(m,False); log(f"{part}: dna={dna} pp={m.get_editor_property('post_process_anim_blueprint')}")
        EAL.save_loaded_asset(ch,False); EAL.save_directory(DNA,False,True)
    finally:
        if S.is_object_added_for_editing(ch): S.remove_object_to_edit(ch)
    return ch
if __name__=="__main__":
    try: run(os.environ.get("VMH_NAME","VidMH"),os.environ.get("VMH_DIR","/Game/MetaHumans"),os.environ.get("VMH_PRESET",""))
    except Exception: unreal.log_error("VMH FAIL "+traceback.format_exc())
