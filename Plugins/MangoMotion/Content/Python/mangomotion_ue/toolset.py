# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Mango Motion tools for AI agents, served through Unreal's MCP server."""
import json
import unreal
import toolset_registry

_LIB = unreal.MangoMotionEditorLibrary


def _tracker():
    return unreal.get_editor_subsystem(unreal.MangoMotionTrackerSubsystem)


def _studio():
    return unreal.get_editor_subsystem(unreal.MangoMotionStudioSubsystem)


def _do(ok, subsystem):
    """Every refused action explains itself."""
    if not ok:
        raise RuntimeError(subsystem.get_error() if subsystem == _studio() else
                           "Another tracker job is running, wait for it" if subsystem.is_running() else subsystem.get_status())


def _save(asset):
    if not _LIB.save_asset(asset):
        raise RuntimeError(f"{asset.get_path_name()} was made, but could not be saved")


def _actor(label):
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
    found = [a for a in actors if a.get_actor_label() == label]
    if len(found) != 1:
        raise RuntimeError(f"{len(found)} actors are labelled '{label}', need exactly one")
    return found[0]


def _load(path, cls):
    asset = unreal.load_asset(path)
    if not isinstance(asset, cls):
        raise RuntimeError(f"{path} is not a {cls.__name__}")
    return asset


@unreal.uclass()
class MangoMotionToolset(unreal.ToolsetDefinition):
    """Turn video files into body and face animation and assemble cutscenes from them."""

    @toolset_registry.tool_call
    @staticmethod
    def setup_status() -> str:
        """Is the tracker installed on this PC? Installing downloads files, so only the user can start it: Window > Mango Motion > Set up.

        Returns:
            JSON with setup_needed, state (ready, missing, outdated, running), home (its folder), gpu_model, progress (0-1), step
            and, after a failed setup, error and fix.
        """
        s = unreal.get_editor_subsystem(unreal.MangoMotionSetupSubsystem)
        s.refresh()
        state = s.get_state()
        return json.dumps({"setup_needed": state != unreal.MangoMotionSetupState.READY, "state": state.name.lower(), "home": s.get_home(),
                           "gpu_model": s.has_gpu_model(), "progress": s.get_progress(), "step": s.get_step(), "error": s.get_error(), "fix": s.get_fix()})

    @toolset_registry.tool_call
    @staticmethod
    def track_video(mode: str, video_path: str, take_name: str) -> str:
        """Start tracking a video file in the background. Poll tracker_status until running is false.

        Args:
            mode: body, face or both.
            video_path: Absolute path of the video file.
            take_name: Name for the take files.

        Returns:
            Tracker status as JSON.
        """
        if not _tracker().track_video(mode, video_path, take_name):
            raise RuntimeError(_tracker().get_status())
        return MangoMotionToolset.tracker_status()

    @toolset_registry.tool_call
    @staticmethod
    def tracker_status() -> str:
        """Progress of the current or last job: tracking, make_session, process_session or export_bvh.

        Returns:
            JSON with running, progress (0-1), status, take_files, session_path, exported_files and, after
            process_session, quality with score (0-100), advice and cameras.
        """
        t = _tracker()
        q = t.get_quality()
        quality = None if q.score < 0 else {
            "score": q.score, "advice": list(q.advice),
            "cameras": [{"id": c.id, "used": c.used, "reproj_px": c.reproj_px, "coverage": c.coverage, "note": c.note}
                        for c in q.cameras]}
        return json.dumps({"running": t.is_running(), "progress": t.get_progress(), "status": t.get_status(),
                           "take_files": list(t.get_last_take_files()), "session_path": t.get_session_path(),
                           "exported_files": list(t.get_exported_files()), "quality": quality})

    @toolset_registry.tool_call
    @staticmethod
    def import_take(take_file: str, skeletal_mesh: str, folder: str, asset_name: str, root_motion: bool = False,
                    head_rotation: bool = False) -> str:
        """Bake a .vmtake.json file into an AnimSequence and save it.

        Args:
            take_file: Absolute path of the take file.
            skeletal_mesh: Asset path of the target mesh (MetaHuman body or face, Manny, ...).
            folder: Content folder, e.g. /Game/Mocap.
            asset_name: Name of the AnimSequence. An existing one is overwritten.
            root_motion: Body only: put horizontal travel on the root bone.
            head_rotation: Face only: also write head rotation. Keep off when layering over a body take.

        Returns:
            Asset path of the AnimSequence.
        """
        anim = _LIB.import_take(take_file, _load(skeletal_mesh, unreal.SkeletalMesh), folder, asset_name, root_motion, head_rotation)
        if not anim:
            raise RuntimeError("Import failed, see LogMangoMotion in the output log")
        _save(anim)
        return anim.get_path_name()

    @toolset_registry.tool_call
    @staticmethod
    def build_cutscene(actor_label: str, body_anim: str, folder: str, asset_name: str) -> str:
        """Create or update a Level Sequence that plays a body animation on a character in the open level.

        Args:
            actor_label: Label of the character actor in the level.
            body_anim: Asset path of the body AnimSequence.
            folder: Content folder for the Level Sequence.
            asset_name: Name of the Level Sequence.

        Returns:
            Asset path of the Level Sequence.
        """
        seq = _LIB.build_cutscene(folder, asset_name, _actor(actor_label), _load(body_anim, unreal.AnimSequence))
        if not seq:
            raise RuntimeError("Build failed, see LogMangoMotion in the output log")
        _save(seq)
        return seq.get_path_name()

    @toolset_registry.tool_call
    @staticmethod
    def set_face_layer(sequence: str, actor_label: str, face_anim: str, offset_seconds: float = 0.0) -> bool:
        """Add or replace the face animation of a cutscene. The body layer is not touched.

        Args:
            sequence: Asset path of the Level Sequence.
            actor_label: Label of the character actor; it needs a component named Face.
            face_anim: Asset path of the face AnimSequence.
            offset_seconds: Start time of the face layer, to sync it with the body.

        Returns:
            True on success.
        """
        seq = _load(sequence, unreal.LevelSequence)
        if not _LIB.set_face_layer(seq, _actor(actor_label), _load(face_anim, unreal.AnimSequence), offset_seconds):
            raise RuntimeError("Failed, see LogMangoMotion in the output log")
        _save(seq)
        return True

    @toolset_registry.tool_call
    @staticmethod
    def studio_start() -> str:
        """Start the multi-camera server, so phones and USB cameras can join. Poll studio_state until phase is ready.

        Returns:
            Studio state as JSON.
        """
        _do(_studio().start_studio(), _studio())
        return MangoMotionToolset.studio_state()

    @toolset_registry.tool_call
    @staticmethod
    def studio_state() -> str:
        """State of the multi-camera server, its cameras and the last recording.

        Returns:
            JSON with phase (off, starting, ready, countdown, recording, uploading, stopping), status, error, join_url
            (phones open it, or scan its QR code in the Mango Motion tab), elapsed, cameras, usb_cameras and session_path
            (set when all footage of the last recording has arrived).
        """
        s = _studio()
        state = s.get_state()
        return json.dumps({
            "phase": s.get_phase().name.lower(), "status": s.get_status(), "error": s.get_error(),
            "join_url": state.join_url, "elapsed": s.get_elapsed(),
            "cameras": [{"id": c.id, "label": c.label, "type": c.type, "role": c.role, "connected": c.connected,
                         "ready": c.ready, "recording": c.recording, "battery": c.battery, "sync_ms": c.sync_ms,
                         "upload": c.upload, "error": c.error} for c in state.cameras],
            "usb_cameras": [{"index": d.index, "name": d.name, "enabled": d.enabled} for d in s.get_usb_cameras()],
            "session_path": s.get_session_path(), "warnings": list(state.last_warnings)})

    @toolset_registry.tool_call
    @staticmethod
    def studio_set_camera(camera_id: str, label: str, role: str) -> str:
        """Name a camera and choose what it films.

        Args:
            camera_id: Id from studio_state.
            label: Name for people, e.g. Left phone.
            role: body, or face for a close-up camera.

        Returns:
            Studio state as JSON.
        """
        _do(_studio().set_camera(camera_id, label, role), _studio())
        return MangoMotionToolset.studio_state()

    @toolset_registry.tool_call
    @staticmethod
    def studio_record(name: str, height_cm: float = 0.0, countdown_seconds: float = 0.0) -> str:
        """Record with all connected cameras. Poll studio_state: phase recording means it runs, else read error.

        Args:
            name: Name of the recording.
            height_cm: Height of the performer, gives the animation the right size. 0 = unknown.
            countdown_seconds: Time to walk into position first.

        Returns:
            Studio state as JSON.
        """
        _do(_studio().start_recording(name, height_cm, countdown_seconds), _studio())
        return MangoMotionToolset.studio_state()

    @toolset_registry.tool_call
    @staticmethod
    def studio_stop_recording() -> str:
        """Stop recording. Poll studio_state until phase is ready and session_path is set, then use process_session.

        Returns:
            Studio state as JSON.
        """
        _do(_studio().stop_recording(), _studio())
        return MangoMotionToolset.studio_state()

    @toolset_registry.tool_call
    @staticmethod
    def studio_stop() -> str:
        """Turn the multi-camera server off. Not possible while recording.

        Returns:
            Studio state as JSON.
        """
        _do(_studio().stop_studio(), _studio())
        return MangoMotionToolset.studio_state()

    @toolset_registry.tool_call
    @staticmethod
    def make_session(video_paths: list[str], name: str, face_video: str = "", height_cm: float = 0.0) -> str:
        """Combine ordinary videos of one performance, filmed from different sides, into a session folder.
        Poll tracker_status until running is false, then give its session_path to process_session.

        Args:
            video_paths: Absolute paths of the videos that show the whole body.
            name: Name of the session.
            face_video: Optional absolute path of a close-up of the face, filmed at the same time.
            height_cm: Height of the performer. 0 = unknown.

        Returns:
            Tracker status as JSON.
        """
        _do(_tracker().make_session(video_paths, face_video, name, height_cm), _tracker())
        return MangoMotionToolset.tracker_status()

    @toolset_registry.tool_call
    @staticmethod
    def process_session(session_path: str, take_name: str, height_cm: float = 0.0, mode: str = "auto") -> str:
        """Turn a session folder into take files in the background. Poll tracker_status until running is false,
        then use import_take on its take_files.

        Args:
            session_path: Folder with a session.json, from studio_state or make_session.
            take_name: Name for the take files.
            height_cm: Height of the performer. 0 = use the height in the session.
            mode: auto, body, face or both. auto adds the face when there is a face camera.

        Returns:
            Tracker status as JSON.
        """
        _do(_tracker().process_session(session_path, take_name, height_cm, mode), _tracker())
        return MangoMotionToolset.tracker_status()

    @toolset_registry.tool_call
    @staticmethod
    def export_fbx(animation: str, file_path: str, with_mesh: bool = True) -> str:
        """Export an AnimSequence as FBX for Blender, Maya or Unity. Body animations keep their bones; face
        animations become the 52 ARKit weights as animated properties on the root bone.

        Args:
            animation: Asset path of the AnimSequence.
            file_path: Absolute path of the .fbx file. An existing file is overwritten.
            with_mesh: Body only: also export the character.

        Returns:
            Path of the file.
        """
        if not _LIB.export_fbx(_load(animation, unreal.AnimSequence), file_path, with_mesh):
            raise RuntimeError("Export failed, see LogMangoMotion in the output log")
        return file_path

    @toolset_registry.tool_call
    @staticmethod
    def export_bvh(take_files: list[str], file_path: str) -> str:
        """Export take files as BVH in the background. Poll tracker_status until running is false and read exported_files.

        Args:
            take_files: Absolute paths of a body take, a face take or both. The face goes to a .csv next to the .bvh.
            file_path: Absolute path of the .bvh file.

        Returns:
            Tracker status as JSON.
        """
        _do(_tracker().export_bvh(take_files, file_path), _tracker())
        return MangoMotionToolset.tracker_status()
