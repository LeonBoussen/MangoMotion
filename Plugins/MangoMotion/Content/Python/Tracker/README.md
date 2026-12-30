# Mango Motion tracker

The Python part of the plugin. It turns video into body motion and ARKit face curves (`*.vmtake.json`), which the C++ part turns into
animation. The whole project, with guides: https://github.com/LeonBoussen/MangoMotion

**Users do not have to open this folder.** The panel in Unreal (*Window > Mango Motion*) installs and starts everything.

## Where things are
This folder is only read, never written to. Python, its packages and the models are installed once per PC in a folder that the user picks,
here called `<home>`. `%LOCALAPPDATA%\MangoMotion\install.json` says where it is. `setup.ps1` installs it, with SHA-256 checks on all
downloads: exact packages from `requirements.lock`, models from `models.json`.

## Commands
Run from **this folder**:

```bat
<home>\venv\Scripts\python.exe -B -m mangomotion <command>
```

```
offline --mode body --input body.mp4 --out-dir D:\takes --name scene1
offline --mode face --input closeup.mp4 --out-dir D:\takes --name scene1
session --out D:\takes --name scene1 --height 178 [--face close.mp4] left.mp4 front.mp4 right.mp4
multi --session D:\takes\scene1 --out-dir D:\takes [--calibration D:\takes\scene0\calibration.json]
export --take scene1_body.vmtake.json --take scene1_face.vmtake.json --out scene1.bvh
live --mode both --source clip.mp4 --record D:\takes --name test
live --mode both --source 0 --preview          (opens the webcam)
devices                                        (does not switch a camera on)
doctor                                         (is this PC ready? changes nothing)
```

To look at a take without Unreal: `python.exe -B -m mangomotion.render TAKE.vmtake.json check.png 6`.

Useful options of `offline`: `--height 180` (performer in cm, sets the scale), `--fov 60` (camera field of view of the long side; affects
depth travel), `--smooth 0.5..2`, `--lean auto|DEG`, `--no-straighten`, `--no-foot-lock`, `--neutral auto|none|SECONDS` (relaxed face),
`--face-gain 1.2`, `--model heavy|full`, `--backend rtmw3d` (extra GPU model; better 2D placement of arms and shoulders, noisier depth;
falls back to MediaPipe; its training data is a concern for commercial work). `live --record` keeps the raw data and runs the better
offline clean-up at the end.

## Filming
- Fixed camera, whole body in view including the feet, one person, plain light, little motion blur.
- Start with a second of standing straight: it calibrates proportions, knee bend and camera tilt.
- Face: close-up from the front, start with a relaxed face.

## Several cameras
2 to 6 body cameras, started at any moment, no calibration props. The performer walks around for some ten seconds, whole body in view.
The code is in `mangomotion/multiview/` (map in its `__init__.py`).
- Two cameras: about 90 degrees apart, both in front (45 degrees left and right). Never opposite each other.
- Four: spread around, at least two of them seeing the face. Put them down level and firmly.
- Give the height; without it the size is a guess (the average adult).
- Not modelled: phones that zoom, refocus or stabilise the picture strongly, a camera carried by hand, two performers.

## BVH export
`mangomotion/bvh.py` describes the axes, rest pose and bones. The command reads its own file back and reports how far the skeleton is
from the take. Joint limits and jump smoothing are applied to hands, fingers, feet and head only.

## Limits
- One camera cannot measure depth well: movement towards or away from it is the least accurate axis.
- A moving camera is read as movement of the performer. There is one performer; with more people it picks one.
- Fast spins, floor work and strong occlusion can swap left and right.
- `--lean auto` and the knee correction assume that the performer stands straight at some moment.
- Contact is only solved for feet, not for hands or knees.
- MediaPipe has no `tongueOut` (always 0) and hardly reacts on `cheekPuff`, `jawLeft/Right` and `noseSneer`.
- In live mode the fingers are about one frame older than the body.
