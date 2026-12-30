# Copyright 2026 Leon Boussen. All Rights Reserved.
"""python -m mangomotion session: ordinary video files -> session folder."""


def add_args(p):
    p.add_argument("--out", required=True, help="folder that holds the sessions")
    p.add_argument("--name", required=True)
    p.add_argument("--height", type=float, help="height of the performer in cm")
    p.add_argument("--face", help="close-up of the face")
    p.add_argument("videos", nargs="+", metavar="VIDEO", help="videos of the whole body, one per camera")


def run(a):
    if a.height is not None and not 40 <= a.height <= 300:
        raise ValueError("--height is in centimetres (40..300)")
    if len(a.videos) + bool(a.face) > 7 or len(a.videos) > 6:
        raise ValueError("At most six body videos and one face video")
    import os

    from .events import emit
    from .multiview.session import make_session
    folder = make_session(a.out, a.name, a.videos, a.height, a.face)
    emit("done", files=[os.path.abspath(os.path.join(folder, "session.json"))])
