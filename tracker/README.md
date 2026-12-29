# VidMocap tracker

Turns a video or webcam into body motion and ARKit face curves for the Unreal plugin. The data format is in
`../docs/PROTOCOL.md`. Run everything from this folder with `.venv\Scripts\python.exe`.

```
python -m vidmocap offline --mode body --input body.mp4 --out-dir D:\takes --name scene1
python -m vidmocap offline --mode face --input closeup.mp4 --out-dir D:\takes --name scene1
python -m vidmocap live --mode both --source 0 --preview          # opens the webcam
python -m vidmocap live --mode both --source clip.mp4 --record D:\takes --name test
python -m vidmocap devices                                        # does not switch a camera on
python -m vidmocap.render TAKE.vmtake.json check.png 6            # picture to check a take
python -m vidmocap export --take scene1_body.vmtake.json --take scene1_face.vmtake.json --out scene1.bvh
python -m vidmocap doctor                                         # is this PC ready? changes nothing
python -m pytest -q
```

Useful options: `--height 180` (performer in cm, sets the scale), `--fov 60` (camera field of view of the long side;
affects depth travel), `--smooth 0.5..2`, `--lean auto|DEG`, `--no-straighten`, `--no-foot-lock`,
`--neutral auto|none|SECONDS` (relaxed face), `--face-gain 1.2`, `--model heavy|full`,
`--backend rtmw3d` (extra GPU model, Apache-2.0; better 2D placement of arms and shoulders, noisier depth; falls
back to MediaPipe). `live --record` keeps the raw data and runs the better offline clean-up at the end.

## Filming
- Fixed camera, whole body in view including the feet, one person, plain light, little motion blur.
- Start with a second of standing straight: it calibrates proportions, knee bend and camera tilt.
- Face: close-up from the front, start with a relaxed face.

## Installing
`setup.bat` in the project folder does it: Python into `.tools`, packages from `requirements.lock` and models from
`models.json`, all with SHA-256 checks. After changing `requirements*.txt` run `tools\update_locks.bat`.

## BVH export
`vidmocap/bvh.py` describes the axes, rest pose and bones. The command reads its own file back and reports how far the
skeleton is from the take. Joint limits and jump smoothing are applied to hands, fingers, feet and head only.

## Limits
- One camera cannot measure depth well: movement towards/away from it is the least accurate axis.
- A moving camera is read as movement of the performer. There is one performer; with more people it picks one.
- Fast spins, floor work and strong occlusion can swap left and right.
- `--lean auto` and the knee correction assume that the performer stands straight at some moment.
- Contact is only solved for feet, not for hands or knees.
- MediaPipe has no `tongueOut` (always 0) and hardly reacts on `cheekPuff`, `jawLeft/Right` and `noseSneer`.
- In live mode the fingers are about one frame older than the body.

## Several cameras
```
python -m vidmocap session --out D:\takes --name scene1 --height 178 [--face close.mp4] left.mp4 front.mp4 right.mp4
python -m vidmocap multi --session D:\takes\scene1 --out-dir D:\takes [--calibration D:\takes\scene0\calibration.json]
python tools\eval_multiview.py --variants sync,shift,drop        # errors against media\groundtruth
```
2-6 body cameras, started at any moment, no calibration props. The performer has to move around, whole body in view, for
some ten seconds. The code is in `vidmocap/multiview/` (map in its `__init__.py`).
- Two cameras: about 90 degrees apart, both in front (45 degrees left and right). Never opposite each other.
- Four: spread around, at least two of them seeing the face. Put them down level and firmly.
- Give the height; without it the size is a guess (the average adult).
- Not modelled: phones that zoom, refocus or stabilise the picture strongly, a camera carried by hand, two performers.
