# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Live path check: sends take frames as tracker datagrams to the editor's own Live Link source and measures the character."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import json, socket, unreal
B = json.load(open(ROOT + "/media/synthetic/synthetic_body.vmtake.json"))["frames"]; F = json.load(open(ROOT + "/media/synthetic/synthetic_face.vmtake.json"))["frames"]
lib = unreal.MangoMotionEditorLibrary; sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/Mocap/L_Studio")
mh = [a for a in sub.get_all_level_actors() if a.get_actor_label() == "Performer_MetaHuman"][0]
mn = [a for a in sub.get_all_level_actors() if a.get_actor_label() == "Performer_Manny"][0]   # control: a plain looping animation must move
mn.body.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE); mn.body.play_animation(unreal.load_asset("/Game/Mocap/AS_Demo_Body_Manny"), True)
ok = lib.ensure_live_link_source() and lib.ensure_live_link_source(); mh.set_live_preview(True)
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); st = {"n": 0}
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_set_viewport_realtime(True)
world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
def tick(dt):
    n = st["n"]; st["n"] += 1
    f = min(n, 149); k = f if n < 300 else 0
    if n % 2 == 0:
        for fr, t in ((B[k], "body"), (F[30 if 150 < n < 300 else 0], "face")): s.sendto(json.dumps({"v": 1, "type": t, "seq": n, **fr}).encode(), ("127.0.0.1", 54321))
    if n in (4, 280):
        lid = mh.face.get_socket_location("FACIAL_L_EyelidUpperA"); pp = mh.face.get_post_process_instance()
        unreal.log(f"LIVE n={n} source={ok} anim={mh.body.get_anim_instance().get_class().get_name()} control={mn.body.get_socket_location('hand_r').z:.1f} hand_r_z={mh.body.get_socket_location('hand_r').z:.1f} blinkL={pp.get_curve_value('CTRL_expressions_eyeBlinkL') if pp else None} subjects={[str(x.subject_name) for x in unreal.LiveLinkBlueprintLibrary.get_live_link_subjects(True, True)]}")
    if n == 300: s.sendto(b"garbage{", ("127.0.0.1", 54321)); s.sendto(b'{"type":"body","p":[1]}', ("127.0.0.1", 54321))
    if n > 330:
        mh.set_live_preview(False); unreal.log(f"LIVE survived garbage, off anim={mh.body.get_anim_instance()}"); unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()
h = unreal.register_slate_post_tick_callback(tick)
