# MovVidCap

![Four camera views of one performer become one animation in Unreal Engine](docs/images/banner.png)

**Turn video into character animation in Unreal Engine 5.8.** Put a few phones around a performer, scan a QR code, record,
and get one body animation. Add the face at the same time or another day. No suit, no markers, no phone app, no cloud.

[Guide for people](docs/GUIDE.md) · [Guide for AI agents](docs/AI.md) · [Tutorial video](docs/tutorial/tutorial.mp4) · [Design plan](docs/design_plan.md) · [MIT licence](LICENSE)

> Inside Unreal the plugin and its panel are called **VidMocap**.

## Install

**You need:** 64-bit Windows 10 or 11, [Git](https://git-scm.com/download/win), about 10 GB of free space, and Unreal
Engine 5.8 from the Epic Games Launcher.

```bat
git clone https://github.com/LeonBoussen/MovVidCap.git
cd MovVidCap
.\setup.bat build
```

`setup.bat build` puts a private Python, the tracking models and a C++ compiler inside this folder, then compiles the Unreal
plugin. It needs no admin rights, and continues where it stopped if you run it again.

Then double-click **`start_editor.bat`** and open **Window > VidMocap**.

**Only want to record, or export for Blender, without Unreal?** Run `setup.bat` without `build` (3 GB) and double-click
`start_studio.bat`.

### One line for AI agents

Paste this to your coding agent:

```text
Install MovVidCap for me: clone https://github.com/LeonBoussen/MovVidCap, read docs/AI.md in it and follow its "Install" section.
```

Or run the whole installation as one command:

```bat
cmd /c "git clone https://github.com/LeonBoussen/MovVidCap.git && cd MovVidCap && set VIDMOCAP_NO_PAUSE=1&& .\setup.bat build"
```

## Watch the tutorial

[![Watch the tutorial](docs/images/tutorial.png)](docs/tutorial/tutorial.mp4)

Three minutes, from placing the phones to the finished cutscene, with [subtitles](docs/tutorial/tutorial.srt). The phones in
it are simulated. It was made before the face recorder below, so for that part follow the [guide](docs/GUIDE.md#8-add-the-face).

## Features

![Four cameras on the left, the resulting animation on the right](docs/images/demo.gif)

- **Phones as cameras.** Scan a QR code and the browser becomes a synchronised camera. Phones record on their own, so a
  short Wi-Fi drop loses nothing.
- **USB cameras, webcams and existing videos** work too, and can be mixed with phones.
- **No calibration board.** Walk around for about ten seconds and the software works out where the cameras stand.
- **Add the face later.** Press one button, choose a phone, webcam or video, and act along while the cutscene plays. The face
  is placed in sync, and the body stays as it was.
- **Cutscenes in one click.** Body, hands and face land on a MetaHuman in a Level Sequence.
- **Live preview** with one webcam.
- **Export** to FBX and BVH, with the face as a CSV table.
- **Quality score** after every recording, with tips for each camera.
- **AI-ready.** The editor offers its functions as MCP tools, and every command prints JSON.

| Connect cameras by QR code | Add the face later |
|---|---|
| ![Panel with a QR code and four connected phones](docs/images/panel-cameras.png) | ![Panel that records a face while the cutscene plays](docs/images/panel-face.png) |

## Accuracy

Average distance to the true joint positions, over four test clips:

| Cameras | Body | Hands | Feet |
|---|---|---|---|
| 1 | 11.2 cm | 13.8 cm | 11.9 cm |
| 2 | 4.3 cm | 6.8 cm | 3.8 cm |
| 3 | 2.8 cm | 4.3 cm | 2.7 cm |
| 4 | 2.7 cm | 4.0 cm | 2.6 cm |

These clips show a digital performer filmed by virtual cameras, because only there the truth is known. Expect less from
real rooms, phones and clothes.

## Status and limits

Early version. The full chain is tested with simulated phones and video files. **Real phones, iPhones and USB cameras have
not been tested yet**: [reports are very welcome](https://github.com/LeonBoussen/MovVidCap/issues).

- One performer at a time, and the cameras must stand still.
- The head is rough when no camera sees the face. The tongue is not tracked.
- Windows only. The compiled plugin is not signed, so Windows Smart App Control may block it.
- Only have one camera? Epic's own free markerless plugin does that too, so compare the two. Several cheap cameras are what
  this project is for.

## Documentation

| | |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | **For people:** first recording, camera placement, face, export, solving problems |
| [docs/AI.md](docs/AI.md) | **For AI agents:** install, commands, MCP tools, architecture, tests, rules |
| [docs/design_plan.md](docs/design_plan.md) | Where motion capture stands today, what others do well and badly, and what comes next here |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | Take files, joint order, coordinates and the live stream |
| [docs/MULTICAM.md](docs/MULTICAM.md) | Session folders, calibration and the camera server |
| [tracker/README.md](tracker/README.md) | How the Python tracker works |
| [docs/metahuman/FACTS.md](docs/metahuman/FACTS.md) | How MetaHuman bodies and faces are driven |
| [THIRD_PARTY.md](THIRD_PARTY.md) | Licences of everything that setup downloads |

## Contributing

Issues and pull requests are welcome. Run the tests first, see [Develop and test](docs/AI.md#develop-and-test). Please do not
commit Unreal content from Epic, recordings of people without their consent, or model files.

## Licence

The code is under the [MIT licence](LICENSE). Unreal Engine, MetaHuman, the tracking models and the downloaded packages have
their own terms: see [THIRD_PARTY.md](THIRD_PARTY.md), above all before commercial use of the optional GPU model.

Not affiliated with Epic Games. Unreal Engine and MetaHuman are trademarks of Epic Games, Inc.
