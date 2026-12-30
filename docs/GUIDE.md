# Guide for people

From an empty room to a cutscene. You do not need to know Python or C++.
Prefer watching? See the [three-minute tutorial](tutorial/tutorial.mp4). It still shows the
old name, VidMocap, and an older way to start. The steps in the panel are the same.

- [1. Install](#1-install)
- [2. Open the panel](#2-open-the-panel)
- [3. Place the cameras](#3-place-the-cameras)
- [4. Connect phones](#4-connect-phones)
- [5. Record](#5-record)
- [6. Process](#6-process)
- [7. Build the cutscene](#7-build-the-cutscene)
- [8. Add the face](#8-add-the-face)
- [Other ways to work](#other-ways-to-work)
- [Export to Blender and other programs](#export-to-blender-and-other-programs)
- [Solve problems](#solve-problems)
- [Let an AI agent help](#let-an-ai-agent-help)
- [Privacy and safety](#privacy-and-safety)
- [Update, move or remove](#update-move-or-remove)

## 1. Install

You need 64-bit Windows 10 or 11, Unreal Engine **5.8** (free, in the Epic Games Launcher under *Unreal Engine > Library*), and a
project. A project without C++ is fine.

**Put the plugin in your project**

1. Download `MangoMotion-<version>-UE5.8.zip` from [Releases](https://github.com/LeonBoussen/MangoMotion/releases). The number after `UE`
   must be the same as your Unreal version. No zip there yet? [Build it from source](#build-it-from-source).
2. Unpack it: right-click > *Extract All*.
3. Close Unreal. Open the folder of your project, the one with the `.uproject` file. Make a folder `Plugins` in it if there is none, and
   put the folder `MangoMotion` in there.
4. Check: the file `YourProject\Plugins\MangoMotion\MangoMotion.uplugin` must exist. A folder too many, such as
   `Plugins\MangoMotion\MangoMotion\`, is the usual mistake.
5. Open your project. Is *Mango Motion* not in the **Window** menu? Go to **Edit > Plugins**, search for it, tick it, and restart Unreal.

**Set up the tracker (once per PC)**

The tracker is the part that finds people in video. It is too large for the zip, so the plugin downloads it, about 1 GB. Nothing is
downloaded before you press the button.

1. Click the **Mango Motion** button in the toolbar, or **Window > Mango Motion**.
2. Under *Where should it go?* choose a folder on a drive with at least 3 GB free. Use a short path without accents or special characters, such as `D:\MangoMotion`. Do not choose
   a folder inside your project.
3. Press **Set up** and leave Unreal open. It needs no administrator rights. If it stops, read the message and press **Try again**:
   it continues where it stopped.

![The panel before the first use, with the Set up button](images/panel-setup.png)

All your projects use this one folder. In the next project you only copy the plugin.

**MetaHuman.** The plugin puts motion on MetaHuman bodies and faces. If your project misses an Epic plugin or a setting for that, the panel
says so. Press **Fix: switch on** and then **Restart now**. After that Unreal may prepare its shaders again, which takes a while. You use another
character? Choose it under **Settings** at the bottom of the panel, or press **Hide**.

**The extra GPU model** is a more precise body model for NVIDIA cards. It downloads 3 GB more, and setup then needs 8 GB of free space. Read the
[warning about its training data](../THIRD_PARTY.md#models-downloaded-by-setup) before commercial use.

**Your own Python.** Do you not want the plugin to download Python? Install the 64-bit version of Python 3.12 from python.org, and choose its
`python.exe` under **Advanced** before you press *Set up*.

### Build it from source

For developers, or when there is no zip for you. You need [Git](https://git-scm.com/download/win) and about 10 GB of free space in total. Open a
command window in the folder where you want it, for example `D:\`, and run:

```bat
git clone https://github.com/LeonBoussen/MangoMotion.git
cd MangoMotion
.\setup.bat build
```

This installs the tracker in the folder `.runtime` (or updates the one that your PC already has), downloads Microsoft's C++ compiler (it has its own licence), and compiles the plugin. Then:

- `start_editor.bat` opens the test project `MocapStudio` with the plugin in it. The first start takes several minutes, because Unreal
  prepares its shaders.
- `tools\package_plugin.bat` makes the zip for your own projects.

Already have Visual Studio with C++ for games? Run `setup.bat` and then `tools\build.bat`.

## 2. Open the panel

Click the **Mango Motion** button in the toolbar, or **Window > Mango Motion**. You work through the panel from top to bottom. Start with:

- **Scene name:** used for the recording and everything made from it.
- **Performer height (cm):** gives the animation the right size. Without it the size is a guess, about 6 to 8 % off.

## 3. Place the cameras

| Cameras | Where |
|---|---|
| 2 | Both in front, 65 to 90 degrees apart. Never opposite each other. |
| 3 | A third one further round. **This is the biggest improvement.** |
| 4 | One in each corner. Helps the head, and covers for a camera that gets bumped. |

- Put every camera on something firm, level, at chest height. After recording starts it may not move.
- The whole body must stay in the picture, feet included, also when the arms are up.
- At least two cameras should see the face.
- One performer only, even light, clothes that are not too loose.

## 4. Connect phones

**Once per PC**

1. Put the PC and the phones on the same Wi-Fi. Not a guest network: those keep devices apart.
2. If it is your own trusted network, set it to *Private* in Windows: *Settings > Network & internet > Wi-Fi > properties of
   the network*. **Never do this on public Wi-Fi.**
3. Double-click `allow_phones.bat` in `YourProject\Plugins\MangoMotion\Content\Python\Tracker`. It adds one firewall rule so that phones on your own network can reach the recorder. It
   explains the rule and asks for administrator permission. `remove_phone_access.bat` next to it removes it again.

**For every recording**

1. Choose **Several cameras** and press **Set up cameras**. A QR code appears.
2. Scan it with each phone.
3. The first time, the phone warns that the connection is not private. That is expected, because the page comes straight from
   your own PC. Android: *Advanced*, then *Proceed*. iPhone: *Show Details*, then *visit this website*.
4. Choose **Whole body** and tap **Start camera**. Allow the camera when the phone asks.
5. Turn the phone sideways and keep head and feet inside the frame.

![The phone page: choose what to film, then check that head and feet are in the frame](images/phone.png)

**USB cameras and webcams:** tick them under *USB cameras*. Use a separate USB port on the PC for each one if you can. If a
camera shows a low number of pictures per second, add light or use another port.

## 5. Record

1. Wait until every camera says **Ready**, then press **Record**. The countdown gives you time to get into position.
2. **Walk around for about ten seconds and swing your arms.** This is how the software finds out where the cameras stand.
   Somebody who stands still cannot be measured well.
3. Act out your scene.
4. Press **Stop**, and keep the phone pages open until the panel says that the recording is complete.
5. Press **Turn cameras off**. This saves battery and memory.

## 6. Process

Press **Process**. In our test, half a minute of video from four cameras took about 75 seconds on a laptop with an RTX 5070 Ti.
Without an NVIDIA card it takes longer.

You then see a **quality score** and one line per camera. The score says how well the cameras agree with each other. It does
not measure how close the result is to reality, so always look at the animation too. A camera that does not fit is left out,
which works from three cameras up.

The animation is saved as `AS_<scene>_Body`.

## 7. Build the cutscene

1. Click your character in the level, or press **Add character to level**.
2. Press **Build cutscene**. Unreal opens a new sequence, `LS_<scene>`, with the animation on your character.
3. Press Play in Sequencer.

Animations and sequences are saved for you. **Save the level yourself** after you add a character.

## 8. Add the face

**Together with the body:** use one extra phone as a close-up and choose **Face only** on it. The face is added when you
build the cutscene.

**Later, even another day:**

1. Open the level and the cutscene, and press **Add / replace face layer**.
2. Choose what films the face: a phone, a webcam, a video file, or a face animation you already have.
3. Phone: press **Show code for the phone** and scan it. Webcam: press **Turn camera on**. The picture appears in the panel.
4. Press **Record face**. After the countdown the cutscene plays, so you can act along with the body. Recording stops at the end.
5. The face is processed and added by itself, in sync. The body does not change. Not happy? Press **Record face** again.

![The panel records a face while the cutscene plays](images/panel-face.png)

A **video file** starts at the beginning of the cutscene. If the face runs early or late, change **Face offset (s)**: the face moves at once.

Tips for a good close-up: fill the picture with the face, keep the light even, and start with a relaxed face for a second.

## Other ways to work

- **Videos you already have:** choose *Video files*, add one file per camera, and press **Process**. They may start at different
  moments, but must show the same performance.
- **One video:** choose *One video or webcam*, press **Browse** and **Track video**. Quick, but depth is a guess.
- **Live:** switch on *Live Preview* on a MangoMotionPerformer in the Details panel, choose *One video or webcam* and press **Start
  webcam**.
- **Without Unreal:** get the [source](#build-it-from-source), but run `setup.bat` without `build`. `start_studio.bat` then opens the same
  recorder in your browser. To process and export, see [the commands](AI.md#commands).

## Export to Blender and other programs

Use section **4. Export to other software** in the panel.

| Button | Result | Good for |
|---|---|---|
| Export body FBX | bones, and the character if you tick the box | Blender, Maya, Unity |
| Export face FBX | the 52 face values as animated properties | programs that read custom properties. Blender does not |
| Export BVH | plain skeleton (`.bvh`) and the face as a table (`_face.csv`) | Blender, MotionBuilder and most mocap tools |

FBX and BVH were checked in Blender. Maya, Unity and MotionBuilder have not been tested.

**BVH in Blender:** *File > Import > Motion Capture (.bvh)*, set **Scale to 0.01** and tick **Update Scene FPS**.

## Solve problems

**Installing and starting**

| Problem | Solution |
|---|---|
| *Mango Motion* is not in the Window menu | Tick it in **Edit > Plugins** and restart Unreal. Not in that list? Check the folder, see step 4 of [Install](#1-install). |
| Unreal says that the plugin is made for another engine version, or wants to rebuild it | The zip does not fit your Unreal version. Use the zip for your version, or [build from source](#build-it-from-source). Only 5.8 is supported now. |
| Windows blocks the plugin (Smart App Control) | The plugin is not signed. Windows has no exception list for this feature; read [Microsoft's answers](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions) before you decide to turn it off. |
| Packaging your *game* asks for Visual Studio | Unreal does that for every project with a code plugin. Install Visual Studio with *Game development with C++*, or turn Mango Motion off in *Edit > Plugins* before you package. Animations are normal Unreal assets and stay, but a *Mango Motion Performer* in a level needs the plugin. |
| The panel asks for *Set up* again | The tracker folder was moved or deleted, or a new plugin version needs newer packages. Press **Set up**, with the folder where it is now. |
| Set up stops | Read the message in the panel. Usually the internet connection dropped, or a company firewall or VPN blocks downloads. Press the button again. |
| "The MetaHuman character is switched off" or "MetaHumans can look wrong" | Press **Fix: switch on** under the message, then **Restart now**. |
| "There are other files in this folder" | Choose an empty or a new folder for the tracker. |
| "Unreal Engine 5.8 was not found" in a `.bat` file | Install 5.8, or set the environment variable `MANGOMOTION_UE` to its folder. |

**Recording and results**

| Problem | Solution |
|---|---|
| A phone cannot open the page | Same Wi-Fi, not a guest network? Network set to *Private*? Did you allow phones, see [Connect phones](#4-connect-phones)? The doctor below checks the last two. |
| Phones still cannot connect | If somebody pressed *Cancel* when Windows asked about Python, that made a rule that blocks phones. The doctor finds it and says how to delete it. A VPN can also be the cause: fill in *Phone Network Address* in *Project Settings > Plugins > Mango Motion*. |
| A camera was left out | Read its line under the quality score. Often it moved, or did not see the whole body. |
| "The PC ran out of memory" | Close other programs and press *Process* again. |
| Feet slide or arms swap | Whole body in view, firm cameras, more light, one more camera. |
| Fingers are missing | The hands are too small in the picture: come closer or add a camera. |
| The head looks wrong | Let at least two cameras see the face. |

**The doctor** checks your PC, changes nothing, and says what to do. Open a command window in `YourProject\Plugins\MangoMotion\Content\Python\Tracker` and run this, with
your own tracker folder instead of `D:\MangoMotion`:

```bat
D:\MangoMotion\venv\Scripts\python.exe -B -m mangomotion doctor
```

Forgot which folder you chose? The panel shows it under **Settings**, and it is in the file `%LOCALAPPDATA%\MangoMotion\install.json`.

Still stuck? [Open an issue](https://github.com/LeonBoussen/MangoMotion/issues) with the output of the doctor. Remove names and network
addresses from it first.

## Let an AI agent help

Optional. An AI agent such as Claude Code can work the panel's functions through MCP, a standard connection between agents and programs.
Enable two Epic plugins in **Edit > Plugins** of your project: **Unreal MCP** (`ModelContextProtocol`) and **Toolset Registry** (`ToolsetRegistry`), and restart Unreal. Without them everything
else in Mango Motion works as usual. How the agent connects: [AI.md](AI.md#drive-unreal-through-mcp).

## Privacy and safety

- Tracking happens on your PC. Footage goes from the phones to your PC over your own network, and nowhere else.
- No sound is recorded by the phone page.
- The phone page needs the code from the QR image. The controls are only reachable from the PC itself.
- Setup downloads its parts from GitHub, PyPI, Google, Hugging Face (only for `gpu`) and Microsoft (only for `build`).
- Ask people for permission before you film them.

## Update, move or remove

**Update:** close Unreal, delete `Plugins\MangoMotion` in your project and put the new version there. Your animations and recordings are not in
that folder. If the panel then asks for **Set up**, press it and choose the same tracker folder: only what changed is downloaded. From source: `git pull`,
then `setup.bat build`.

**Move the tracker folder:** do not drag it to another place, because Python remembers where it was. Open **Settings** at the bottom of the panel, press **Set up again** and choose the new place.
When that works, delete the old folder. The same button repairs the tracker or adds the GPU model.

**Remove from one project:** close Unreal and delete `Plugins\MangoMotion`. Animations and cutscenes that you made stay and keep working. A *MangoMotionPerformer* that you put in a level does
not, so delete it first.

**Remove from the PC:** also delete the tracker folder and `%LOCALAPPDATA%\MangoMotion`, and take back the permission for phones, see [Connect phones](#4-connect-phones).
Your recordings are in the folder `Takes` of each project.

### Coming from 0.1.0

That version was called MovVidCap, and the plugin VidMocap.

- Your takes (`.vmtake.json`), animations and cutscenes keep working.
- Close Unreal, run `git pull`, then `setup.bat build`. The tracker is now installed in a new place. After that you may delete the old folders `tracker`, `.tools` and
  `MocapStudio\Plugins`. **Keep `MocapStudio\Takes` and `MocapStudio\Content`: those are yours.**
- Allow phones once more, because the firewall rule belongs to the old Python.
- Settings of your own in `MocapStudio\Config\UserGame.ini`: change the heading to `[/Script/MangoMotion.MangoMotionSettings]`.
