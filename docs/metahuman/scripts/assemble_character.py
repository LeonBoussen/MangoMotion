"""Run AFTER the user has downloaded the texture sources in the MetaHuman Character editor (Epic sign-in, see FACTS.md section 6).
Assembles the character to a full MetaHuman Blueprint. Never contacts Epic itself: refuses when the character is not ready.
Env: VMH_NAME (VidMH), VMH_DIR (/Game/MetaHumans), VMH_PIPELINE (CINEMATIC | OPTIMIZED), VMH_QUALITY (CINEMATIC | HIGH | MEDIUM | LOW), VMH_BUILD (/Game/MetaHumans)"""
import unreal, os, traceback
def run(NAME="VidMH", DIR="/Game/MetaHumans", pipeline="CINEMATIC", quality="CINEMATIC", build="/Game/MetaHumans"):
    S=unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); ch=unreal.load_asset(f"{DIR}/{NAME}"); assert ch, f"{DIR}/{NAME} not found"
    p=unreal.MetaHumanCharacterEditorBuildParameters(); p.set_editor_property("pipeline_type",getattr(unreal.MetaHumanDefaultPipelineType,pipeline)); p.set_editor_property("pipeline_quality",getattr(unreal.MetaHumanQualityLevel,quality)); p.set_editor_property("absolute_build_path",build)
    assert S.try_add_object_to_edit(ch)
    try:
        if not S.can_build_meta_human(ch,True): unreal.log_warning("VMH not ready: the log line above says what is missing (rig or texture sources). Do the clicks in FACTS.md section 6 first."); return False
        S.build_meta_human(ch,p)
    finally:
        if S.is_object_added_for_editing(ch): S.remove_object_to_edit(ch)
    unreal.EditorAssetLibrary.save_directory(build,True,True); unreal.log(f"VMH assembled, look in {build}/{NAME}"); return True
if __name__=="__main__":
    e=os.environ.get
    try: run(e("VMH_NAME","VidMH"),e("VMH_DIR","/Game/MetaHumans"),e("VMH_PIPELINE","CINEMATIC"),e("VMH_QUALITY","CINEMATIC"),e("VMH_BUILD","/Game/MetaHumans"))
    except Exception: unreal.log_error("VMH FAIL "+traceback.format_exc())
