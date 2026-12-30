# Copyright 2026 Leon Boussen. All Rights Reserved.
"""`export`: body take -> BVH, face take -> CSV, for Blender, Maya, MotionBuilder and others."""
import json
import os

from . import events


def add_args(ap):
    ap.add_argument("--take", action="append", required=True, metavar="FILE",
                    help="a .vmtake.json file; repeat for a body and a face take")
    ap.add_argument("--out", required=True, metavar="FILE.bvh", help="the face goes to FILE_face.csv next to it")
    ap.add_argument("--no-fingers", action="store_true", help="leave the finger bones out")


def _load(path):
    from .schema import validate_take
    try:
        with open(path, encoding="utf-8") as f:
            take = json.load(f)
    except FileNotFoundError:
        raise ValueError(f"Take file not found: {path}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"This take file cannot be read: {path} ({e})") from None
    try:
        validate_take(take)
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise ValueError(f"This is not a valid Mango Motion take: {path} (problem with: {e})") from None
    return take


def export_body(take, path, fingers=True):
    """Writes the BVH, reads it back and returns the position errors in cm."""
    import numpy as np

    from . import bvh
    P = np.array([f["p"] for f in take["frames"]], float).reshape(-1, 75, 3)
    C = np.array([f["c"] for f in take["frames"]], float)
    joints, root, R = bvh.solve(P, C, take["fps"], fingers)
    tmp = path + ".tmp"
    bvh.write_bvh(tmp, joints, root, R, take["fps"])
    j2, root2, R2, _ = bvh.read_bvh(tmp)
    err = bvh.errors(P, C, bvh.fk(j2, root2, R2))
    os.replace(tmp, path)
    return err


def export_face(take, path):
    import csv
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="ascii") as f:
        w = csv.writer(f)
        w.writerow(["time", *take["curves"]])
        w.writerows([fr["t"], *fr["w"]] for fr in take["frames"])
    os.replace(tmp, path)


def run(a):
    stem, ext = os.path.splitext(os.path.abspath(a.out))
    if ext.lower() != ".bvh":
        raise ValueError("--out must end in .bvh")
    takes = {}
    for path in a.take:
        take = _load(path)
        if take["kind"] in takes:
            raise ValueError(f"Two {take['kind']} takes were given; export them one at a time")
        takes[take["kind"]] = take
    os.makedirs(os.path.dirname(stem), exist_ok=True)
    files = []
    if "body" in takes:
        import numpy as np
        err = export_body(takes["body"], stem + ext, not a.no_fingers)
        body = np.concatenate([v for k, v in err.items() if not k[-1].isdigit()])  # digits: finger bones
        events.status(f"Skeleton matches the take within {body.mean():.2f} cm on average, "
                      f"{np.percentile(body, 99):.2f} cm for 99% of the joints")
        files.append(stem + ext)
    if "face" in takes:
        export_face(takes["face"], stem + "_face.csv")
        files.append(stem + "_face.csv")
    events.emit("done", files=files)
