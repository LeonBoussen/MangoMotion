# Copyright 2026 Leon Boussen. All Rights Reserved.
"""python -m mangomotion multi: a session recorded by several cameras -> take files."""


def add_args(p):
    p.add_argument("--session", required=True, help="folder with session.json")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--name", help="default: the name of the session")
    p.add_argument("--mode", choices=("body", "face", "both"), default="both")
    p.add_argument("--height", type=float, help="height of the performer in cm (default: from the session, else a guess)")
    p.add_argument("--calibration", help="calibration.json of an earlier recording with the cameras in the same place")
    p.add_argument("--report", help="also write a JSON report to this file")
    p.add_argument("--fps", type=float, default=30.0)
    p.add_argument("--backend", choices=("auto", "rtmw3d", "mediapipe"), default="auto",
                   help="auto: RTMW3D with an NVIDIA GPU, else MediaPipe")
    p.add_argument("--no-foot-lock", action="store_true")
    p.add_argument("--neutral", default="auto", help="face calibration: auto, none, or the time of a relaxed face")
    p.add_argument("--face-gain", type=float, default=1.0)
    p.add_argument("--verbose", action="store_true")


def run(a):
    if not 1 <= a.fps <= 240:
        raise ValueError("--fps must be between 1 and 240")
    if a.height is not None and not 40 <= a.height <= 300:
        raise ValueError("--height is in centimetres (40..300)")
    if a.neutral not in ("auto", "none"):
        float(a.neutral)
    from .multiview.pipeline import run as go
    go(a.session, a.out_dir, a.name, a.mode, a.height, a.calibration, a.report, a.fps, a.backend, not a.no_foot_lock,
       a.neutral, a.face_gain, a.verbose)
