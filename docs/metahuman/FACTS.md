# MetaHuman facts, UE 5.8.3 (living document)

> The `.json` files named here come from Epic's assets and are not in this repository. Make them on your PC with `scripts/dump_facts.py` and
> `scripts/build_arkit_table.py`.

Status marks: **[V]** verified by running it or by reading the data/source, **[U]** not verified.
`MHC` = content root `/MetaHumanCharacter`.

## 1. Skeletons and meshes [V]
| part | mesh | skeleton | bones | post process ABP on the mesh |
|---|---|---|---|---|
| body | `MHC/Body/IdentityTemplate/SKM_Body` | `MHC/Female/Medium/NormalWeight/Body/metahuman_base_skel` | 342 | `MHC/Body/ABP_Body_PostProcess` |
| face | `MHC/Face/SKM_Face` | `MHC/Face/Face_Archetype_Skeleton` | 875 | **none** (assign `MHC/Face/ABP_Face_PostProcess` yourself) |
| Manny | `SKM_Manny_Simple` | `SK_Mannequin` | 89 | none |

- Units cm, UE axes. Reference poses incl. fingers: `body_refpose.json`, `face_refpose.json`, `manny_refpose.json`
  (`bones[]`: name, parent, `component` and `local` {loc, quat_xyzw, rot_pitch_yaw_roll, scale}). All ref scales are 1.
- **Meshes face +Y in component space; the character's left is +X, up is +Z.** (toes at +Y of the ankle, `hand_l` at +X.)
  PROTOCOL.md is +X forward, +Y = performer's right. Component = Rz(+90) * protocol: `comp = (-y, x, z)`.
  In a level the skeletal mesh component normally gets a relative yaw of -90, which makes the actor face +X.
- Reference pose is an A-pose, fingers slightly curled. Do not assume bone axes: use the ref pose quaternions.
- Main chain: root, pelvis, spine_01..05, neck_01, neck_02, head, clavicle_/upperarm_/lowerarm_/hand_,
  `{index,middle,ring,pinky}_metacarpal_`, `{index,middle,ring,pinky}_01..03_`, `thumb_01..03_`, thigh_/calf_/foot_/ball_
  with suffix `_l`/`_r`. All other body bones (twist, corrective, toes, ...) are helpers: do not key them,
  ABP_Body_PostProcess drives them.
- Manny has the same names and the same parents for every shared bone; it only adds ik_*, interaction, center_of_mass.
  Proportions differ, so use the target mesh's own ref pose.
- The archetype body and face do NOT have the same size (head bone at z 143.4 in SKM_Body, 154.5 in SKM_Face).
  Use a matching pair exported from a MetaHuman Character for a clean neck.
- The face skeleton contains root, pelvis, spine_01..05, neck_01, neck_02, head (same names as the body), then FACIAL_*.

## 2. ARKit -> CTRL_expressions [V]
- `PA_MetaHuman_ARKit_Mapping` is an **additive** PoseAsset (base pose `Default`) made from `AS_MetaHuman_ARKit_Mapping`.
  Pose name = ARKit name in UpperCamelCase (`EyeBlinkLeft`, `JawOpen`). FName compare is case-insensitive, so
  `eyeBlinkLeft` hits the same pose. The additive result is a plain linear sum:
  `ctrl[c] = sum over arkit k of w[k] * table[k][c]`, no normalisation. RigLogic then clamps every control to 0..1.
- Baking the mapped `CTRL_expressions_*` curves directly gives the same input to RigLogic as Epic's live path.
- `arkit_to_ctrl.json`: Epic's table as stored (lowerCamelCase ARKit key -> {curve: weight}), 51 entries.
  **`mouthClose` has no pose in the asset.** ABP_MH_LiveLink handles it separately:
  `mouthLipsTogether{UL,UR,DL,DR} = clamp(mouthClose / jawOpen, 0, 1)` (0 if jawOpen is 0). Do the same in the baker.
- `arkit_to_ctrl_clean.json` (recommended for the baker): same, minus stored noise (|w| <= 0.1, e.g. browLateralL 0.031
  in unrelated poses), plus `mouthClose` -> `mouthLipsTogether{UL,UR,DL,DR}` 1.0. For that row feed `clamp(mouthClose/jawOpen,0,1)`, not the raw weight.
- The trailing L/R is the character's own side. `eyeLookInLeft` -> `eyeLookRightL` (left eye looking to the character's right).

## 3. Head rotation (from source) [V]
Epic's exporter writes these float curves into the face AnimSequence (MetaHumanPerformanceExportUtils.cpp):
`HeadControlSwitch` = 1, `HeadRoll`, `HeadPitch`, `HeadYaw` in **degrees**, `HeadTranslationX/Y/Z` in cm.

How they are consumed (dumped graphs of the shipped ABPs):
- Both `ABP_Face_PostProcess` and `ABP_Body_PostProcess` do: input pose -> if `HeadControlSwitch` > 0.5 **and** the ABP
  variable (`EnableHeadMovementIK` on the face, `Enable Head Movement IK` on the body) is true: run control rig
  `CR_MetaHuman_HeadMovement_IK_Proc`, which reads the Head* curves -> RigLogic -> output.
- Epic's own comment: "needs to be evaluated only for animations created with MHA".
- The curves act on the component whose animation contains them. Curves in the face animation move the face mesh only;
  curves are copied Body -> Face (CopyPoseFromMesh from attach parent), never Face -> Body.

**[V] Axis mapping, measured in a ticking world (Simulate) one axis at a time, +25 each. The names do not mean what they say:**
| curve, positive value | what the head does | from PROTOCOL `head=[pitch,yaw,roll]` |
|---|---|---|
| `HeadYaw`   | nods **down** | `HeadYaw   = -pitch` |
| `HeadPitch` | tilts to the character's **right** | `HeadPitch = +roll` |
| `HeadRoll`  | turns to the character's **left** | `HeadRoll  = -yaw` |

The curve signs are measured; the right column is derived from them with FRotator signs. Combined rotations were not tested [U].

- **[V] Put head motion on the BODY, not on the face.** Curves (or rotated neck/head bones) in the Body animation move body and face
  together with a closed collar. The same curves in the Face animation move only the face mesh and **open a visible gap at the
  collar**. Compare row 1 (face) and row 2 (body) of `renders/head/contact_sheet.png`.
- [V] Rotating the `head` bone in the Body AnimSequence also works; the face follows (image 8). Bone axes: `head` X = up, Y = forward, Z = character's right,
  so local `Rotator(roll=+25)` turns to the character's left. No curves or control rig needed; most robust for our own baker.
- [V] When both exist, head curves on the Face override the head orientation coming from the Body (they do not add up).
- So for the "face layer later" step: write the face take's head rotation into the body animation (or an additive/override
  section on the Body track), and only `CTRL_expressions_*` into the face animation.

## 4. Face animation through RigLogic
- `ABP_Face_PostProcess`: base = CopyPoseFromMesh(attach parent, bCopyCurves) layered with the component's own input pose,
  then RigLogic. So: **Face component attached to Body component, own AnimSequence on Face, body animation on Body.**
  RigLogic matches curves by name (`CTRL_expressions_jawOpen`, case-insensitive FName), clamps to 0..1 and drives FACIAL_*
  joints, morphs (if the mesh has them) and wrinkle-map material curves.
- **[V] RigLogic reacts to `CTRL_expressions_*` curves in an AnimSequence** (jawOpen = 1 rotates FACIAL_C_Jaw), with two
  requirements, and silently does nothing if one is missing:
  1. `DNAAssetUserData.dna_asset` on the mesh points to a `UDNA` asset. SKM_Face/SKM_Body have it (`SKM_Face_DNA`, `SKM_Body_DNA`).
     **Meshes from `export_geometry` have the user data but with `dna_asset = None`**: export the DNA as well and assign it
     (`scripts/make_character.py` does).
  2. the post
  process ABP. SKM_Face and exported heads have no post process ABP set: set it on the mesh or per component with
  `SetOverridePostProcessAnimBP(ABP_Face_PostProcess_C)`.

- **[V] Render proof:** `renders/cutscene/contact_sheet.png`: one LevelSequence, body AnimSequence on `Body` + face AnimSequence on
  `Face`. jawOpen, blink, smile, combo, brow, gaze and pucker all show. Camera looks at the face, so image right = character's left:
  `eyeBlinkLeft` / `mouthSmileLeft` act on image right = **the character's own left: correct, no swap needed**. Image 15 has a body pose and a
  face pose at the same time. `jawOpen` + `mouthClose` through `mouthLipsTogether*` closes the lips with a dropped jaw.
- **[V] Sequencer and ABP_Face:** if the Face component has an anim class (Epic's BP_MetaHuman sets `ABP_Face`), the skeletal animation track had no
  effect in my test until `params.force_custom_mode = True` on the section. Always set it on the Face section (harmless without an anim class).
- Component setting used by Epic and by us: `visibility_based_anim_tick_option = ALWAYS_TICK_POSE_AND_REFRESH_BONES`.
- **[V] Offscreen testing trap:** with `-RenderOffscreen` no viewport is realtime, so components in the *editor* world never tick and everything
  looks neutral. Either call `LevelSequenceEditorBlueprintLibrary.refresh_current_level_sequence()` after `set_current_time()` (forces one evaluation; enough
  for expressions and bones, **not** for the Head* curves), or use `LevelEditorSubsystem.editor_play_simulate()`, where all works.
  For Simulate use a non-World-Partition level: unsaved actors in the default Open World map do not show up in PIE.

## 5. ABP_MH_LiveLink: what a subject must look like [V, from the graph]
- Skeleton = the BODY skeleton; variables `LLink_Face_Subj` (LiveLinkSubjectName), `LLink_Face_Head` (bool: use head rotation),
  `ForceMHFDS` (bool). Subject role: `LiveLinkBasicRole` (property names + float values).
- Two modes, chosen every frame: if the subject has a property **`CTRL_expressions_mouthUp`** (or ForceMHFDS), it is MHFDS and
  the properties are used 1:1 as curves. Otherwise ARKit mode.
- **ARKit mode:** property names = ARKit names, case-insensitive (`JawOpen` = `jawOpen`), values 0..1; MouthClose handled as above.
  Head: properties `headYaw`, `headPitch`, `headRoll` in roughly **radians** (the ABP multiplies by 50):
  `Rotator(Roll = headYaw*50, Pitch = headRoll*50, Yaw = headPitch*-50)`, applied as HeadRoll/HeadPitch/HeadYaw curves
  with HeadControlSwitch = 1 when LLink_Face_Head is on.
- **MHFDS mode:** raw `CTRL_expressions_*` names plus HeadControlSwitch, HeadRoll, HeadPitch, HeadYaw (degrees),
  HeadTranslationX/Y/Z, MHFDSVersion = 1, DisableFaceOverride = 1. This is what Epic's own sources send, so it is the best
  choice for Mango Motion too: same mapped curves for live and bake. `CTRL_expressions_mouthUp` must be in the list even if 0.

## 6. Epic sign-in: what needs it [V, from source; the calls themselves were not made]
| step | needs login? |
|---|---|
| create a Character asset, use presets, sculpt, preview, export geometry | no |
| `import_body_whole_rig` / `import_from_face_dna` from .dna files | no |
| `request_auto_rigging` | **yes** (cloud) |
| `request_texture_sources` | **yes** (cloud) |
| `build_meta_human` (assembly) | not itself, but refuses unless the character is Rigged **and** has downloaded textures |
- WARNING: `request_auto_rigging` / `request_texture_sources` log in by themselves with a stored Epic session, and otherwise
  open the browser login. Only run them when the user wants that. Start the editor with
  `-NoMetaHumanAccountPortalLoginFallback` to suppress the browser.

### What the user has to click for the good-looking MetaHuman (labels and flow from source, not executed [U])
`VidMH` made by `make_character.py` is already rigged locally, so only the textures are missing (log: "The Character is missing textures,
use Download Texture Sources") [V].
1. Open the project in the normal editor (without `-NoMetaHumanAccountPortalLoginFallback`).
2. Content Browser: `/Game/MetaHumans/VidMH`, double-click. Optionally pick skin/hair/clothes.
   Changing the face shape or using a preset drops/lacks the rig: then click **Create Full Rig** (cloud, same sign-in).
3. Click **Download Texture Sources**. The first time the browser opens Epic's sign-in: log in, accept, return to the editor and wait.
4. Either **Assembly** tab > **Assemble**, or save, close the asset and run `scripts/assemble_character.py` (it checks readiness and refuses otherwise [V];
   the successful path is [U], including how `absolute_build_path` is laid out).
5. Existing animations keep working: same skeletons and curve names. In Sequencer put the body anim on `Body`, the face anim on `Face` with force_custom_mode.

### Best login-free result [V]
`/Game/MetaHumans/` of the test project: `VidMH`, `VidMH_Geo/VidMH_{Head,Body}`, `VidMH_DNA/VidMH_{Head,Body}`, `BP_VidMH` (Root > Body > Face).
Full body, fingers and complete RigLogic face; look = Epic's clay/topology colours, bald, no skin textures (override the materials for something nicer).
Use it elsewhere by running `make_character.py` + `make_actor_bp.py` in the target project, or by copying the folder to the same `/Game/MetaHumans` path.
MetaHuman presets give a face shape, but none of them has high-resolution textures or a face rig (`VMH_PRESET` path of the script is [U]).

## 7. Optional higher-quality face pass: Epic's MetaHuman Animator on the same video [V]
Tested on `sa_Badly_surprised.webm` (1280x720, 30 fps, 101 frames): **4.5 s processing on the GPU, local models, no Epic login,
no calibration, identity or depth.** Output: a normal face AnimSequence on `Face_Archetype_Skeleton`, 253 CTRL_expressions-type curves + 7 Head* curves.
Wink and brow land on the correct side: `renders/animator/compare.png`. One bearded face, one clip: mouth quality hardly tested [U].
- `python scripts/extract_frames.py VIDEO DIR`, then `VMH_QUIT=1 VMH_FRAMES=.. VMH_FPS=.. VMH_DEST=.. VMH_TAKE=.. run_ue_script.sh PROJECT animator_mono.py --gpu`
  (`-nullrhi` does not work: `can_process()` is False), or call it inside the editor (`run(frames, fps, dest, take, start, end, head)`; end exclusive).
- Frames dir must contain only the images; fps must be the real one (variable-rate video: resample first, otherwise it drifts from the body take).
- Set `head=False` (VMH_HEAD=0) when the body animation already has head motion: exported Head* curves on the face open the collar gap (section 3).
- Epic's own `process_monocular_performance.py` does the same from a ready FootageCaptureData, but ignores its --start-frame/--end-frame,
  and `export_performance.py` hardcodes `/Game/MetaHumans/Common/Face/Face_Archetype_Skeleton`. `create_capture_data.py` only ingests Live Link Face / HMC takes.
- "Unspecified device class, assuming iPhone 13" is a harmless warning. Level sequence export is not supported headless.
- `body_tracking` exists on the performance asset, but no plugin in the engine implements the tracker interface.

## 8. Scripts (`scripts/`), all parameters as env vars or function arguments
| script | does |
|---|---|
| `run_ue_script.sh PROJECT SCRIPT [--gpu]` | headless run; `--gpu` renders offscreen and the script must quit the editor itself |
| `make_character.py` | create rigged character + export meshes, DNA, post process ABPs |
| `make_actor_bp.py` | Actor BP Root > Body(-90 yaw) > Face |
| `assemble_character.py` | after sign-in: assemble |
| `animator_mono.py`, `extract_frames.py` | section 7 |
| `render_cutscene_test.py` | proof renders of body + face in a LevelSequence |
| `vmh_lib.py` | `arkit_to_ctrl`, `new_sequence`, `set_curves`, cameras. Needs `../arkit_to_ctrl_clean.json` |
| `dump_facts.py`, `build_arkit_table.py` | regenerate the JSON files |
Calling from Git Bash without `run_ue_script.sh`: `/Game/..` env values get rewritten to Windows paths; set `MSYS2_ENV_CONV_EXCL=VMH_`.
In a running editor: put `scripts/` on `sys.path`, import, call `run()` / `make_bp()`.
Needed plugins: see `MocapStudio/MocapStudio.uproject`.
