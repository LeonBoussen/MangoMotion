# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Several unsynchronised, uncalibrated cameras around one performer -> one take. See docs/MULTICAM.md.

session.py    session folder, calibration.json        tracks.py     2D detections per camera
sync.py       coarse clock offsets                     calibrate.py  bundle adjustment of cameras and clocks
swaps.py      left/right mix-ups per view              fuse.py       3D trajectories from all views
world.py      floor, facing direction, metric scale    head.py       head orientation, face per moment
solve.py      everything in order, quality and advice

Inside the solver the world is right-handed, Z up, centimetres; UE space is (x, -y, z)."""
