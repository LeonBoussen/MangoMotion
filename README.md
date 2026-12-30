# Mango Motion

![Four camera views of one performer become one animation in Unreal Engine](docs/images/banner.png)

**Turn video into character animation in Unreal Engine 5.8.** Put a few phones around a performer, scan a QR code, record,
and get one body animation. Add the face at the same time or another day. No suit, no markers, no phone app, no cloud.

[Install](#install) · [Guide for people](docs/GUIDE.md) · [Guide for AI agents](docs/AI.md) · [Tutorial video](docs/tutorial/tutorial.mp4) · [Design plan](docs/design_plan.md) · [MIT licence](LICENSE)

## Install

**You need:** 64-bit Windows 10 or 11, Unreal Engine **5.8** from the Epic Games Launcher, and about 3 GB of free space.

### A. Add it to your project

Works in every Unreal 5.8 project, also in projects without C++.

1. Download `MangoMotion-<version>-UE5.8.zip` from [Releases](https://github.com/LeonBoussen/MangoMotion/releases) and unpack it.
   The number after `UE` must be the same as your Unreal version.
2. Close Unreal. Put the folder `MangoMotion` in the folder `Plugins` of your project. Make `Plugins` if it is not there.
   You then have `YourProject\Plugins\MangoMotion\MangoMotion.uplugin`.
3. Open your project and click the **Mango Motion** button in the toolbar, or **Window > Mango Motion**. Not there? Go to **Edit > Plugins**, search for *Mango Motion*,
   tick it and restart Unreal.
4. Press **Set up** in the panel. It downloads the tracker, about 1 GB, to a folder that you choose. You do this **once per PC**:
   your other projects use the same folder.

![The panel before the first use, with the Set up button](docs/images/panel-setup.png)

No zip on the Releases page yet? Make it yourself with option B.

### B. Build it from source

For developers, and for everybody who wants the newest version. You also need [Git](https://git-scm.com/download/win), a C++ compiler
and about 10 GB in total. No compiler? `setup.bat build` downloads Microsoft's, which has its own licence.

```bat
git clone https://github.com/LeonBoussen/MangoMotion.git
cd MangoMotion
.\setup.bat build
```

Double-click `start_editor.bat` to open the test project with the plugin in it. To use the plugin in your own project, run
`tools\package_plugin.bat`. It makes the zip of option A.

### C. One line for AI agents

```text
Install Mango Motion in my Unreal project: clone https://github.com/LeonBoussen/MangoMotion, read docs/AI.md in it and follow its "Install" section.
```

## Watch the tutorial

[![Watch the tutorial](docs/images/tutorial.png)](docs/tutorial/tutorial.mp4)

Three minutes, from placing the phones to the finished cutscene, with [subtitles](docs/tutorial/tutorial.srt). The phones in it are
simulated. **The video still shows the old name, VidMocap, and an older way to start.** The steps in the panel are the same. It was
also made before the face recorder, so for that part follow the [guide](docs/GUIDE.md#8-add-the-face).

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
- **AI-ready.** The editor can offer its functions as MCP tools, and every command prints JSON.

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
not been tested yet**: [reports are very welcome](https://github.com/LeonBoussen/MangoMotion/issues).

- One performer at a time, and the cameras must stand still.
- The head is rough when no camera sees the face. The tongue is not tracked.
- Windows only, Unreal Engine 5.8 only. The compiled plugin is not signed, so Windows Smart App Control may block it.
- Only have one camera? Epic's own free markerless plugin does that too, so compare the two. Several cheap cameras are what
  this project is for.

## Documentation

| | |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | **For people:** first recording, camera placement, face, export, solving problems |
| [docs/AI.md](docs/AI.md) | **For AI agents:** install, commands, MCP tools, architecture, tests, rules |
| [docs/design_plan.md](docs/design_plan.md) | Where motion capture stands today, what others do well and badly, and what comes next here |
| [docs/PLUGIN.md](docs/PLUGIN.md) | How the plugin and the tracker installation fit together |
| [docs/FAB.md](docs/FAB.md) | Checklist for publishing on Fab, the store of Epic |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | Take files, joint order, coordinates and the live stream |
| [docs/MULTICAM.md](docs/MULTICAM.md) | Session folders, calibration and the camera server |
| [Tracker/README.md](Plugins/MangoMotion/Content/Python/Tracker/README.md) | How the Python tracker works |
| [docs/metahuman/FACTS.md](docs/metahuman/FACTS.md) | How MetaHuman bodies and faces are driven |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |
| [THIRD_PARTY.md](THIRD_PARTY.md) | Licences of everything that setup downloads |

## Contributing

Issues and pull requests are welcome, above all reports from real rooms with real phones. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

The code is under the [MIT licence](LICENSE). Unreal Engine, MetaHuman, the tracking models and the downloaded packages have
their own terms: see [THIRD_PARTY.md](THIRD_PARTY.md), above all before commercial use of the optional GPU model.

Not affiliated with Epic Games. Unreal Engine and MetaHuman are trademarks of Epic Games, Inc.
