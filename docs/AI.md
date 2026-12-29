# Guide for AI agents

Facts, commands and rules for an agent that installs, uses or changes this project. People: see [GUIDE.md](GUIDE.md).

- [What this is](#what-this-is) · [Install](#install) · [Commands](#commands) · [Drive Unreal through MCP](#drive-unreal-through-mcp)
- [Architecture](#architecture) · [Settings](#settings) · [Develop and test](#develop-and-test) · [Rules](#rules) · [Pitfalls](#pitfalls)

## What this is

Repository MovVidCap; the Unreal plugin, panel and Python package are called VidMocap / `vidmocap`. Windows only, Unreal Engine 5.8.

```
videos, phones, USB cameras -> Python tracker -> *.vmtake.json -> C++ plugin -> AnimSequence -> Level Sequence, FBX
                                                      \-> BVH + CSV
```

## Install

1. Check: Windows 64-bit, `git`, 10 GB free (3 GB without Unreal), a short path without special characters. Unreal 5.8 must be
   installed by the user through the Epic Games Launcher; you cannot do that for them.
2. Run, from cmd or PowerShell (keep the `.\`: some agent shells do not search the current folder):
   ```bat
   cmd /c "git clone https://github.com/LeonBoussen/MovVidCap.git && cd MovVidCap && set VIDMOCAP_NO_PAUSE=1&& .\setup.bat build"
   ```
   It downloads about 3 GB and compiles, so allow a long timeout or run it in the background. It is safe to run again.
   Tell the user that `build` downloads Microsoft's compiler, which has its own licence.
3. Exit codes of `setup.bat`: `0` = ready. `2` = installed, but the check found something: read the lines above it.
   Anything else = failed: the last lines say what to do.
4. Verify:
   ```bat
   cd tracker
   .\.venv\Scripts\python -m vidmocap doctor
   ```
5. Start with `start_editor.bat`. The first start takes minutes (shaders).

| Option | Adds |
|---|---|
| none | tracker, camera server, BVH export |
| `build` | private C++ compiler in `toolchain\`, compiled plugin |
| `gpu` | RTMW3D body model for NVIDIA cards. Its training data is a [licence concern](../THIRD_PARTY.md) for commercial work: ask the user first |

**Leave to the user:** `tools\allow_phones.bat` (firewall rule, administrator prompt), setting a network to *Private*, any Epic
login. Unreal in another place: environment variable `VIDMOCAP_UE`.

## Commands

Run from `tracker\` with `.venv\Scripts\python -m vidmocap <command>`; `--help` works everywhere.

| Command | Use |
|---|---|
| `session --out DIR --name NAME [--height CM] [--face CLOSEUP] VIDEO VIDEO ...` | videos of one performance to a session folder |
| `multi --session DIR --out-dir DIR [--name N] [--mode body\|face\|both] [--height CM] [--report FILE]` | session to takes |
| `offline --mode body\|face\|both --input VIDEO --out-dir DIR [--name N]` | one video to takes |
| `export --take FILE [--take FILE] --out FILE.bvh` | takes to BVH, face to `FILE_face.csv` |
| `studio --takes-dir DIR [--open]` | camera server for phones and USB cameras |
| `live --mode ... --source 0\|VIDEO [--record DIR --name N]` | stream to Unreal over UDP |
| `devices` | list cameras without switching them on |
| `doctor [--fix]` | check the PC; `--fix` repairs model files |

Complete example without Unreal:

```bat
.\.venv\Scripts\python -m vidmocap session --out D:\takes --name Scene1 --height 178 left.mp4 right.mp4 --face closeup.mp4
.\.venv\Scripts\python -m vidmocap multi --session D:\takes\Scene1 --out-dir D:\takes
.\.venv\Scripts\python -m vidmocap export --take D:\takes\Scene1_body.vmtake.json --take D:\takes\Scene1_face.vmtake.json --out D:\takes\Scene1.bvh
```

**Output:** one JSON object per line on stdout; everything else goes to stderr. Exit code 0 = success.
`{"event":"progress","value":0.42}`, `{"event":"status","message":"..."}`, `{"event":"quality","score":94,"advice":[...],"cameras":[...]}`,
`{"event":"done","files":["..."]}`, `{"event":"error","message":"..."}`.

`score` says how well the cameras agree, not how close the result is to reality. Say so when you report it.

## Drive Unreal through MCP

While the project is open the editor serves MCP at `http://127.0.0.1:8765/mcp`; [`.mcp.json`](../.mcp.json) registers it for Claude Code.
Change the port with `-ModelContextProtocolPort=N`. Epic's server offers `list_toolsets`, `describe_toolset` and
`call_tool`; ours is in `VidMocapToolset`. Call `list_toolsets` for its full name. **Send every argument, also the optional ones.**

| Tool | Arguments |
|---|---|
| `track_video` | mode, video_path, take_name |
| `tracker_status` | |
| `make_session` | video_paths, name, face_video `""`, height_cm `0` |
| `process_session` | session_path, take_name, height_cm `0`, mode `"auto"` |
| `import_take` | take_file, skeletal_mesh, folder, asset_name, root_motion `false`, head_rotation `false` |
| `build_cutscene` | actor_label, body_anim, folder, asset_name |
| `set_face_layer` | sequence, actor_label, face_anim, offset_seconds `0` |
| `studio_start`, `studio_state`, `studio_stop_recording`, `studio_stop` | |
| `studio_set_camera` | camera_id, label, role (`body` or `face`) |
| `studio_record` | name, height_cm `0`, countdown_seconds `0` |
| `export_fbx` | animation, file_path, with_mesh `true` |
| `export_bvh` | take_files, file_path |

**Body from videos:** `make_session`, poll `tracker_status` until `running` is false, `process_session` with `session_path`, poll
again, `import_take` on each of `take_files`, `build_cutscene`.

**Record with phones:** `studio_start`, poll `studio_state` until `phase` is `ready`, show the user `join_url`, wait until the
cameras are ready, `studio_record`, `studio_stop_recording`, poll until `phase` is `ready` and `session_path` is set, `process_session`.

**Add a face later:** get a face take with `track_video` (mode `face`) or with one camera in the role `face` and `process_session`
(mode `face`). Then `import_take` with the *face* mesh and `head_rotation` false, and `set_face_layer`. Leave the body alone.
In the panel the button *Add / replace face layer* does all of this, and works out the offset itself.

Default meshes that come with Unreal: `/MetaHumanCharacter/Body/IdentityTemplate/SKM_Body` and `/MetaHumanCharacter/Face/SKM_Face`.

## Architecture

| Path | What |
|---|---|
| `tracker/vidmocap/` | Python package. Each command is `cli_<name>.py`; keep its top-level imports light |
| `tracker/vidmocap/multiview/` | self-calibration, synchronisation and fusion of several cameras; map in its `__init__.py` |
| `tracker/vidmocap/studio/` | camera server: HTTPS for phones, control API on 127.0.0.1 with a token |
| `MocapStudio/Plugins/VidMocap/Source/VidMocap/` | runtime: take loader, pose solver, Live Link source, performer actor, settings |
| `MocapStudio/Plugins/VidMocap/Source/VidMocapEditor/` | editor: `SVidMocapPanel` (panel), `VidMocapTracker` and `VidMocapStudio` (child processes), `VidMocapEditorLibrary` (import, cutscene, export) |
| `MocapStudio/Plugins/VidMocap/Content/Python/vidmocap_ue/toolset.py` | the MCP tools |
| `tools/` | setup, build, tests, release. `tools/dev/` holds maintainer checks |

Contracts: [PROTOCOL.md](PROTOCOL.md) between tracker and plugin, [MULTICAM.md](MULTICAM.md) for sessions and the camera server. Change
the contract and both sides together.

**Coordinates:** Unreal centimetres, left-handed, X forward, Y right, Z up. Performer faces +X in takes; Unreal meshes face +Y. "Left" is
always the performer's left.

## Settings

`Project Settings > Plugins > VidMocap`, section `[/Script/VidMocap.VidMocapSettings]` in `MocapStudio/Config/DefaultGame.ini`. Put personal
values, such as your own character, in `MocapStudio/Config/UserGame.ini`: Unreal reads it last and git ignores it.

```ini
[/Script/VidMocap.VidMocapSettings]
DefaultBodyMesh=/Game/MyHero/Body.Body
DefaultFaceMesh=/Game/MyHero/Face.Face
LiveBodyMesh=/Game/MyHero/Body.Body
PhoneNetworkAddress=192.168.1.10
```

| Environment variable | Meaning |
|---|---|
| `VIDMOCAP_UE` | folder of Unreal Engine 5.8 |
| `VIDMOCAP_NO_PAUSE` | batch files do not wait for a key |
| `VIDMOCAP_FAKE_USB` | `Name=video.mp4;Other=video2.mp4`: video files instead of real USB cameras in the camera server |

## Develop and test

```bat
tools\build.bat                                             :: close Unreal first
tools\run_tests.bat                                         :: plugin tests, report in MocapStudio\Saved\Logs\tests.log
tracker\.venv\Scripts\python -m pytest tracker\tests        :: tracker tests, a few minutes
```

Tests that need local footage in `media\` or Chrome are skipped when those are missing. The checks in `tools\dev` also need the
maintainer's own level, character and footage, which are not in this repository. Useful ones: `studio_check.bat` (camera
subsystem and its faults), `face_check.bat` + `face_flow.py` (face layer, with real clicks), `demo.bat` + `sheet.py` (stills to look at).
`tracker\tools\eval_multiview.py` measures accuracy.

After a change in `tracker\requirements*.txt` run `tools\update_locks.bat`.

## Rules

- **Never switch on a real camera in an automated test.** Use a video file or `VIDMOCAP_FAKE_USB`.
- Never commit Unreal content (`MocapStudio/Content`), recordings, models, tokens or keys.
- The editor adds `[/Script/AndroidFileServerEditor...]` with a `SecurityToken` to `DefaultEngine.ini`. Leave that section out of commits.
- No Epic login, firewall or network change without the user's explicit consent.
- Do not run an editor, the solver and simulated phones beside other heavy jobs: memory fills up quickly.
- Check licences of code **and** weights **and** body model before you add a tracking model. "MIT" repositories that need SMPL, SMPL-X or
  MANO are not free for commercial use. See the [design plan](design_plan.md#licence-traps).
- Judge animation by looking at it. Logs alone have missed real bugs.

## Pitfalls

- `tools\build.bat` with an open editor links a second DLL (`-0001.dll`) that is not loaded. Close the editor and build again.
- An offscreen editor does not tick components: Sequencer works, the live preview does not.
- `USkeletalMeshComponent::SetUpdateAnimationInEditor` does nothing before the component is registered.
- The editor stops animating the level when another window has focus; `TickLiveCharacters` works around that for live sessions.
- Do not enable `SequencerAnimMixerToolset`: it pulls in MovieSceneAnimMixer, which stops normal animation tracks from playing.
- Slate test clicks report success even when another window covers the button. Check the result, not the click.
- A MetaHuman face runs an animation class that wins from Sequencer, unless the section has `bForceCustomMode`.
