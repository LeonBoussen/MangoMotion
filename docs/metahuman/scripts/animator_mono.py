"""Epic's MetaHuman Animator on an ordinary video (optional face pass, UE 5.8). Needs the MetaHuman (Animator) plugin and a GPU; no calibration/identity/depth.
Input: directory with extracted frames only (f_00000.png ...; see extract_frames.py). Writes a face AnimSequence with CTRL_expressions_* + Head* curves.
Env: VMH_FRAMES (dir), VMH_FPS (30), VMH_DEST (/Game/MangoMotion/Animator), VMH_TAKE (Take), VMH_START, VMH_END (exclusive), VMH_HEAD (1: export head curves), VMH_QUIT (1: quit the editor when done).
From the shell: VMH_QUIT=1 run_ue_script.sh PROJECT animator_mono.py --gpu   (without --gpu there is no RHI and can_process() is False)"""
import unreal, os, time, traceback
def _new(name,dest,cls,fac):
    p=f"{dest}/{name}"
    return unreal.load_asset(p) if unreal.EditorAssetLibrary.does_asset_exist(p) else unreal.AssetToolsHelpers.get_asset_tools().create_asset(name,dest,cls,fac)
def run(frames, fps=30.0, dest="/Game/MangoMotion/Animator", take="Take", start=None, end=None, head=True, skeleton="/MetaHumanCharacter/Face/Face_Archetype_Skeleton"):
    E=unreal.EditorAssetLibrary; assert os.path.isdir(frames), frames
    img=_new(take+"_Img",dest,unreal.ImgMediaSource,unreal.ImgMediaSourceFactoryNew()); img.set_sequence_path(frames.replace("\\","/")); num=round(fps*1000)
    img.set_editor_property("frame_rate_override",unreal.FrameRate(num,1000) if num%1000 else unreal.FrameRate(num//1000,1))
    cap=_new(take+"_Capture",dest,unreal.FootageCaptureData,unreal.FootageCaptureDataFactory()); cap.set_editor_property("image_sequences",[img])
    m=cap.get_editor_property("metadata"); m.set_editor_property("frame_rate",float(fps)); cap.set_editor_property("metadata",m)
    perf=_new(take+"_Performance",dest,unreal.MetaHumanPerformance,unreal.MetaHumanPerformanceFactoryNew())
    perf.set_editor_property("input_type",unreal.DataInputType.MONO_FOOTAGE); perf.set_editor_property("footage_capture_data",cap)
    if start is not None: perf.set_editor_property("start_frame_to_process",start)
    if end is not None: perf.set_editor_property("end_frame_to_process",end)
    assert perf.can_process(), "performance cannot process: started with -nullrhi (use --gpu), or invalid frame rate/frames"
    perf.set_blocking_processing(True); t=time.time(); err=perf.start_pipeline()
    unreal.log(f"VMH animator pipeline: {err} processed={perf.get_number_of_processed_frames()} seconds={time.time()-t:.1f}"); assert err==unreal.StartPipelineErrorType.NONE
    x=unreal.MetaHumanPerformanceExportAnimationSettings(); x.show_export_dialog=False; x.package_path=dest; x.asset_name=take+"_Face"; x.enable_head_movement=head
    x.target_skeleton_or_skeletal_mesh=unreal.load_asset(skeleton); x.export_range=unreal.PerformanceExportRange.PROCESSING_RANGE
    seq=unreal.MetaHumanPerformanceExportUtils.export_animation_sequence(perf,x); assert seq
    for a in (img,cap,perf,seq): E.save_loaded_asset(a,False)
    unreal.log(f"VMH animator sequence: {seq.get_path_name()} length={seq.get_play_length():.2f}"); return seq
if __name__=="__main__":
    e=os.environ; i=lambda k:int(e[k]) if k in e else None
    try: run(e["VMH_FRAMES"],float(e.get("VMH_FPS","30")),e.get("VMH_DEST","/Game/MangoMotion/Animator"),e.get("VMH_TAKE","Take"),i("VMH_START"),i("VMH_END"),e.get("VMH_HEAD","1")!="0")
    except Exception: unreal.log_error("VMH FAIL "+traceback.format_exc())
    if e.get("VMH_QUIT")=="1": unreal.SystemLibrary.quit_editor()
