# Guide for people

From an empty room to a cutscene. You do not need to know Python or C++.
Prefer watching? See the [three-minute tutorial](tutorial/tutorial.mp4).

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
- [Privacy and safety](#privacy-and-safety)
- [Update or remove](#update-or-remove)

## 1. Install

You need 64-bit Windows 10 or 11, [Git](https://git-scm.com/download/win), and Unreal Engine **5.8** (free, in the Epic Games
Launcher under *Unreal Engine > Library*).

Open a command window in the folder where you want the project, for example `D:\`, and run:

```bat
git clone https://github.com/LeonBoussen/MovVidCap.git
cd MovVidCap
.\setup.bat build
```

| Command | What you get | Free space |
|---|---|---|
| `setup.bat` | recording with phones, tracking, BVH export | 3 GB |
| `setup.bat build` | the same, plus the Unreal plugin | 10 GB |
| `setup.bat gpu` | the same as `setup.bat`, plus a more precise body model for NVIDIA cards. Read the [warning about its training data](../THIRD_PARTY.md#models-downloaded-by-setup) before commercial use | 8 GB |

You may combine them: `setup.bat build gpu`. Use a short folder path without accents or special characters. If setup stops,
read the yellow line and run the same command again: it continues where it stopped.

`build` downloads Microsoft's C++ compiler, which has its own licence. Already have Visual Studio with C++ for games? Run
`setup.bat` and then `tools\build.bat` instead.

## 2. Open the panel

Double-click **`start_editor.bat`**. The first start takes several minutes because Unreal prepares its shaders.
Then click **Window** in the menu bar and choose **VidMocap**.

You work through the panel from top to bottom. Start with:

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
3. Run `tools\allow_phones.bat`. It adds one firewall rule so that phones on your own network can reach the recorder. It
   explains the rule and asks for administrator permission. `tools\remove_phone_access.bat` removes it again.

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
- **Live:** switch on *Live Preview* on a VidMocapPerformer in the Details panel, choose *One video or webcam* and press **Start
  webcam**.
- **Without Unreal:** `start_studio.bat` opens the same recorder in your browser. To process and export, see
  [the commands](AI.md#commands).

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

Start with the check. It changes nothing and says what to do:

```bat
cd tracker
.venv\Scripts\python -m vidmocap doctor
```

| Problem | Solution |
|---|---|
| "The compiled plugin is missing" | Run `setup.bat build`. |
| Windows blocks the plugin (Smart App Control) | The plugin is compiled on your PC and not signed. Windows has no exception list for this feature; read [Microsoft's answers](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions) before you decide to turn it off. |
| Unreal is not found | Install 5.8, or set the environment variable `VIDMOCAP_UE` to its folder. |
| "The tracker is not installed", or you moved the folder | Run `setup.bat` again. |
| A phone cannot open the page | Same Wi-Fi, not a guest network? Network set to *Private*? Did you run `tools\allow_phones.bat`? The doctor checks the last two. |
| Phones still cannot connect | If somebody pressed *Cancel* when Windows asked about Python, that made a rule that blocks phones. The doctor finds it and says how to delete it. A VPN can also be the cause: fill in *Phone Network Address* in *Project Settings > Plugins > VidMocap*. |
| A camera was left out | Read its line under the quality score. Often it moved, or did not see the whole body. |
| "The PC ran out of memory" | Close other programs and press *Process* again. |
| Feet slide or arms swap | Whole body in view, firm cameras, more light, one more camera. |
| Fingers are missing | The hands are too small in the picture: come closer or add a camera. |
| The head looks wrong | Let at least two cameras see the face. |

Still stuck? [Open an issue](https://github.com/LeonBoussen/MovVidCap/issues) with the output of the doctor. Remove names and network
addresses from it first.

## Privacy and safety

- Tracking happens on your PC. Footage goes from the phones to your PC over your own network, and nowhere else.
- No sound is recorded by the phone page.
- The phone page needs the code from the QR image. The controls are only reachable from the PC itself.
- Setup downloads its parts from GitHub, PyPI, Google, Hugging Face (only for `gpu`) and Microsoft (only for `build`).
- Ask people for permission before you film them.

## Update or remove

**Update:** close Unreal, then run `git pull` and `setup.bat build`.

**Remove:** run `tools\remove_phone_access.bat`, delete the project folder, and delete `%LOCALAPPDATA%\VidMocap`. Copy your own
recordings out of `MocapStudio\Takes` first.
