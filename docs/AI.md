# Guide for AI agents

Facts, commands and rules for an agent that installs, uses or changes this project. People: see [GUIDE.md](GUIDE.md).

- [What this is](#what-this-is) · [Install](#install) · [Commands](#commands) · [Drive Unreal through MCP](#drive-unreal-through-mcp)
- [Architecture](#architecture) · [Settings](#settings) · [Develop and test](#develop-and-test) · [Rules](#rules) · [Pitfalls](#pitfalls)

## What this is

Mango Motion: a plugin for Unreal Engine 5.8, Windows only. `MangoMotion` in code and paths, `mangomotion` in Python. Until version 0.1.0 it was called
MovVidCap / VidMocap; takes keep the extension `.vmtake.json`, and old assets still load.

```
videos, phones, USB cameras -> Python tracker -> *.vmtake.json -> C++ plugin -> AnimSequence -> Level Sequence, FBX
                                                      \-> BVH + CSV
```

Two parts: the **plugin** (one copy per project) and the **tracker installation**, called `<home>` here (Python, packages, models; once per PC, any
folder). [PLUGIN.md](PLUGIN.md) is the contract for both.

## Install

Check first: Windows 64-bit, free space, and a short path without special characters. Unreal 5.8 must be installed by the user through the Epic
Games Launcher; you cannot do that for them. Ask which project gets the plugin, and where `<home>` may be (default suggestion: `D:\MangoMotion`
or another short path).

**1. Get the plugin.** Close Unreal first.
- A zip `MangoMotion-<version>-UE5.8.zip` exists on [Releases](https://github.com/LeonBoussen/MangoMotion/releases): unpack it, so that
  `YourProject\Plugins\MangoMotion\MangoMotion.uplugin` exists. 3 GB free is enough.
- No release: build it (10 GB free). Run from cmd or PowerShell, and keep the `.\`, because some agent shells do not search the current folder:
  ```bat
  cmd /c "git clone https://github.com/LeonBoussen/MangoMotion.git && cd MangoMotion && set MANGOMOTION_NO_PAUSE=1&& .\setup.bat build && tools\package_plugin.bat"
  ```
  Then unpack the zip from `dist\` in the project. This also does step 2: the tracker goes to `.runtime\` in the clone, unless this PC already has one or `MANGOMOTION_HOME` is set. Keep the clone
  then, or set `MANGOMOTION_HOME` first. Tell the user that `build` downloads Microsoft's compiler, which has its own licence.

**2. Install the tracker**, if `%LOCALAPPDATA%\MangoMotion\install.json` does not exist yet. The user can press *Set up* in the panel, or you run:

```bat
powershell -NoProfile -ExecutionPolicy Bypass -File YourProject\Plugins\MangoMotion\Content\Python\Tracker\setup.ps1 -Dir D:\MangoMotion -Json
```

A download of about 1 GB (4 GB with `-Gpu`): allow a long timeout or run it in the background. `-Python FILE` uses the user's own 64-bit Python 3.12
instead of downloading one. `-Json` prints one event per line, the last one is `done` or `error` with a
`fix`. It is safe to stop and run again.

**3. Verify**, with the working folder `YourProject\Plugins\MangoMotion\Content\Python\Tracker`:

```bat
<home>\venv\Scripts\python.exe -B -m mangomotion doctor
```

**4. Enable it:** open the project. If *Window > Mango Motion* is missing, add `{"Name": "MangoMotion", "Enabled": true}` to `Plugins` in the `.uproject` with
Unreal closed. The first start can take minutes (shaders).

| `setup.bat` in this repository | Adds |
|---|---|
| no option | tracker: camera server, tracking, BVH export |
| `build` | private C++ compiler in `toolchain\`, compiled plugin |
| `gpu` | RTMW3D body model for NVIDIA cards (`-Gpu` in `setup.ps1`). Its training data is a [licence concern](../THIRD_PARTY.md) for commercial work: ask the user first |

Exit codes of `setup.bat`: `0` = ready. `2` = installed, but the check found something: read the lines above it. Anything else = failed: the last lines
say what to do.

**Leave to the user:** the firewall rule for phones (`allow_phones.bat` in the `Tracker` folder, also in `tools\`; administrator prompt), setting a network to *Private*, any Epic login.

## Commands

Run from `Plugins\MangoMotion\Content\Python\Tracker` with `<home>\venv\Scripts\python.exe -B -m mangomotion <command>`. `<home>` is in
`%LOCALAPPDATA%\MangoMotion\install.json`. `-B` keeps Python from writing into the plugin folder. `--help` works everywhere.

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
<home>\venv\Scripts\python.exe -B -m mangomotion session --out D:\takes --name Scene1 --height 178 left.mp4 right.mp4 --face closeup.mp4
<home>\venv\Scripts\python.exe -B -m mangomotion multi --session D:\takes\Scene1 --out-dir D:\takes
<home>\venv\Scripts\python.exe -B -m mangomotion export --take D:\takes\Scene1_body.vmtake.json --take D:\takes\Scene1_face.vmtake.json --out D:\takes\Scene1.bvh
```

**Output:** one JSON object per line on stdout; everything else goes to stderr. Exit code 0 = success.
`{"event":"progress","value":0.42}`, `{"event":"status","message":"..."}`, `{"event":"quality","score":94,"advice":[...],"cameras":[...]}`,
`{"event":"done","files":["..."]}`, `{"event":"error","message":"..."}`.

`score` says how well the cameras agree, not how close the result is to reality. Say so when you report it.

## Drive Unreal through MCP

Optional; the panel works without it. It uses two Epic plugins that are off by default: **ModelContextProtocol** (shown as *Unreal MCP*) and
**ToolsetRegistry**. In the user's own project:
1. Enable both in *Edit > Plugins* and restart.
2. Switch the server on: *Editor Preferences > Model Context Protocol*, start automatically. Epic's default address is `http://127.0.0.1:8000/mcp`.
3. Register that address with the agent, for example `claude mcp add --transport http unreal http://127.0.0.1:8000/mcp`.

The test project `MocapStudio` has this done, on port **8765**, and [`.mcp.json`](../.mcp.json) registers that for Claude Code. Change the port with
`-ModelContextProtocolPort=N`.

Epic's server offers `list_toolsets`, `describe_toolset` and
`call_tool`; ours is in `MangoMotionToolset`. Call `list_toolsets` for its full name. **Send every argument, also the optional ones.**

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
| `Plugins/MangoMotion/Content/Python/Tracker/mangomotion/` | Python package. Each command is `cli_<name>.py`; keep its top-level imports light |
| `.../mangomotion/multiview/` | self-calibration, synchronisation and fusion of several cameras; map in its `__init__.py` |
| `.../mangomotion/studio/` | camera server: HTTPS for phones, control API on 127.0.0.1 with a token |
| `Plugins/MangoMotion/Content/Python/Tracker/setup.ps1` | installs `<home>`; used by the panel and by `setup.bat` |
| `Plugins/MangoMotion/Source/MangoMotion/` | runtime: take loader, pose solver, Live Link source, performer actor, settings |
| `Plugins/MangoMotion/Source/MangoMotionEditor/` | editor: `SMangoMotionPanel` (panel), `SMangoMotionSetup` + `MangoMotionSetup` (first-time setup), `MangoMotionHome` (finds `<home>`), `MangoMotionProjectCheck` (what the project misses), `MangoMotionTracker` and `MangoMotionStudio` (child processes), `MangoMotionEditorLibrary` (import, cutscene, export) |
| `Plugins/MangoMotion/Content/Python/mangomotion_ue/toolset.py` | the MCP tools |
| `MocapStudio/` | test project without C++; loads the plugin from `Plugins/` |
| `tests/tracker/` | tracker tests |
| `tools/` | build, packaging, tests, phone access. `tools/dev/` holds maintainer checks |

Contracts: [PROTOCOL.md](PROTOCOL.md) between tracker and plugin, [MULTICAM.md](MULTICAM.md) for sessions and the camera server. Change
the contract and both sides together.

**Coordinates:** Unreal centimetres, left-handed, X forward, Y right, Z up. Performer faces +X in takes; Unreal meshes face +Y. "Left" is
always the performer's left.

## Settings

*Project Settings > Plugins > Mango Motion*, section `[/Script/MangoMotion.MangoMotionSettings]` in `Config/DefaultGame.ini` of the project. In this repository, put
personal values, such as your own character, in `MocapStudio/Config/UserGame.ini`: Unreal reads it last and git ignores it.

```ini
[/Script/MangoMotion.MangoMotionSettings]
DefaultBodyMesh=/Game/MyHero/Body.Body
DefaultFaceMesh=/Game/MyHero/Face.Face
LiveBodyMesh=/Game/MyHero/Body.Body
PhoneNetworkAddress=192.168.1.10
```

| Environment variable | Meaning |
|---|---|
| `MANGOMOTION_HOME` | tracker installation to use; wins from the project setting *Tracker folder* and from `install.json` |
| `MANGOMOTION_UE` | folder of Unreal Engine 5.8, for the batch files |
| `MANGOMOTION_NO_PAUSE` | batch files do not wait for a key |
| `MANGOMOTION_FAKE_USB` | `Name=video.mp4;Other=video2.mp4`: video files instead of real USB cameras in the camera server |

## Develop and test

```bat
tools\build.bat                                             :: close Unreal first
tools\run_tests.bat                                         :: plugin tests, report in MocapStudio\Saved\Logs\tests.log
<home>\venv\Scripts\python.exe -B -m pytest tests\tracker   :: tracker tests, a few minutes
tools\package_plugin.bat                                    :: zip for other projects, in dist\
```

Tests that need local footage in `media\` or Chrome are skipped when those are missing. The checks in `tools\dev` also need the
maintainer's own level, character and footage, which are not in this repository. Useful ones: `studio_check.bat` (camera
subsystem and its faults), `face_check.bat` + `face_flow.py` (face layer, with real clicks), `demo.bat` + `sheet.py` (stills to look at).
`tools\dev\eval_multiview.py` measures accuracy.

After a change in `requirements*.txt` of the tracker run `tools\update_locks.bat`. Every installation then asks for *Set up* again.

## Rules

- **Never switch on a real camera in an automated test.** Use a video file or `MANGOMOTION_FAKE_USB`.
- Never commit Unreal content (`MocapStudio/Content`), recordings, models, tokens or keys.
- The editor adds `[/Script/AndroidFileServerEditor...]` with a `SecurityToken` to `DefaultEngine.ini`. Leave that section out of commits.
- `UMangoMotionSetupSubsystem::StartSetup` downloads: only the button in the panel may call it, no script and no MCP tool.
- Never write into the plugin folder at run time: it may be shared or read-only.
- Keep the [rules of Epic's store](PLUGIN.md#rules-of-epics-store-fab): file names, copyright line, no download or program start without a click.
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
