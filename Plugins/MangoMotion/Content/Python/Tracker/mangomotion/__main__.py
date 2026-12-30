# Copyright 2026 Leon Boussen. All Rights Reserved.
import argparse
import importlib
import os
import sys

from . import events

# each lives in cli_<name>.py with add_args(parser) and run(args), see docs/MULTICAM.md
EXTRA = {"studio": "camera page: phones by QR code and USB cameras, records session folders",
         "session": "make a session folder from ordinary videos of one performance",
         "multi": "combine the cameras of a session into body and face takes",
         "export": "takes to BVH (body) and CSV (face)",
         "doctor": "check this PC and say what to fix"}


def build_parser(extra=None):
    ap = argparse.ArgumentParser(prog="python -m mangomotion", description="Mango Motion: video or webcam to animation data")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--mode", choices=("body", "face", "both"), default="both")
    common.add_argument("--name")
    common.add_argument("--fps", type=float, default=30.0, help="frame rate of the take (default 30)")
    common.add_argument("--fov", type=float, default=60.0, help="camera field of view of the long image side, degrees")
    common.add_argument("--height", type=float, help="height of the performer in cm (default: as measured)")
    common.add_argument("--lean", default="auto", help="forward tilt to remove: auto, or degrees")
    common.add_argument("--model", choices=("heavy", "full"),
                        help="pose model (default: heavy offline, full live)")
    common.add_argument("--backend", choices=("mediapipe", "rtmw3d"), default="mediapipe",
                        help="rtmw3d adds a GPU model for the body joints")
    common.add_argument("--no-hands", action="store_true")
    common.add_argument("--no-foot-lock", action="store_true")
    common.add_argument("--no-straighten", action="store_true", help="keep the knee bend exactly as measured")
    common.add_argument("--smooth", type=float, default=1.0, help="smoothing strength; 0.5 = less, 2 = more")
    common.add_argument("--neutral", default="auto",
                        help="face calibration: auto, none, or the time in seconds of a relaxed face")
    common.add_argument("--face-gain", type=float, default=1.0)
    o = sub.add_parser("offline", parents=[common], help="track one video file")
    o.add_argument("--input", required=True)
    o.add_argument("--out-dir", required=True)
    o.add_argument("--start", type=float)
    o.add_argument("--end", type=float)
    v = sub.add_parser("live", parents=[common], help="track a webcam or video and stream it to Unreal")
    v.add_argument("--source", default="0", help="camera index or video file")
    v.add_argument("--port", type=int, default=54321)
    v.add_argument("--preview", action="store_true")
    v.add_argument("--record", metavar="DIR")
    v.add_argument("--loop", action="store_true", help="repeat a video source")
    v.add_argument("--stop-file")
    v.add_argument("--stdin-stop", action="store_true")
    sub.add_parser("devices", help="list the cameras of this PC")
    for name, text in EXTRA.items():
        p = sub.add_parser(name, help=text, description=text)
        if name == extra:
            importlib.import_module(f".cli_{name}", __package__).add_args(p)
    return ap


def check(a):
    if a.cmd != "devices" and a.model is None:
        a.model = "heavy" if a.cmd == "offline" else "full"
    if a.cmd == "devices":
        return
    if not 1 <= a.fps <= 240:
        raise ValueError("--fps must be between 1 and 240")
    if not 10 <= a.fov <= 150:
        raise ValueError("--fov must be between 10 and 150")
    if a.height is not None and not 40 <= a.height <= 300:
        raise ValueError("--height is in centimetres (40..300)")
    if not 0.1 <= a.smooth <= 10:
        raise ValueError("--smooth must be between 0.1 and 10")
    if a.name and (os.path.basename(a.name) != a.name or any(c in a.name for c in '<>:"/\\|?*')):
        raise ValueError("--name must be a plain file name")
    if a.lean != "auto":
        float(a.lean)
    if a.neutral not in ("auto", "none"):
        float(a.neutral)
    if a.cmd == "offline" and a.end is not None and a.end <= (a.start or 0):
        raise ValueError("--end must be later than --start")


def main(argv=None):
    events.capture_stdout()
    try:
        args = sys.argv[1:] if argv is None else argv
        a = build_parser(args[0] if args and args[0] in EXTRA else None).parse_args(argv)
    except SystemExit as e:
        if e.code:
            events.emit("error", message="Invalid command line, see stderr")
        return e.code or 0
    try:
        if a.cmd in EXTRA:
            importlib.import_module(f".cli_{a.cmd}", __package__).run(a)
            return 0
        check(a)
        if a.cmd == "devices":
            from .devices import list_devices
            events.emit("devices", devices=list_devices())
        elif a.cmd == "offline":
            from .offline import run_offline
            run_offline(a)
        else:
            from .live import run_live
            run_live(a)
        return 0
    except KeyboardInterrupt:
        events.emit("error", message="Interrupted")
        return 130
    except Exception as e:  # the plugin only sees stdout, so every failure must become an event
        import traceback
        traceback.print_exc()
        events.emit("error", message=f"{e}" or type(e).__name__)
        return 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()  # os._exit drops what is still buffered, such as --help
    sys.stderr.flush()
    os._exit(code)  # MediaPipe worker threads can otherwise delay the exit
