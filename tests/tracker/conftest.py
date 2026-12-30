import json
import os
import subprocess
import sys

import cv2
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.join(REPO, "Plugins", "MangoMotion", "Content", "Python", "Tracker")     # the working folder of the tracker
CLIPS = os.path.join(REPO, "media", "clips")
sys.dont_write_bytecode = True      # nothing is written in the plugin folder, also not by tests
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"


def clip(name):
    p = os.path.join(CLIPS, name)
    if not os.path.exists(p):
        pytest.skip(f"test clip {name} is missing")
    return p


def cli(*args, **kw):
    r = subprocess.run([sys.executable, "-m", "mangomotion", *map(str, args)], cwd=ROOT, capture_output=True, text=True,
                       timeout=90, stdin=subprocess.DEVNULL, **kw)
    return r.returncode, [json.loads(line) for line in r.stdout.splitlines()]


@pytest.fixture(scope="session")
def offline(tmp_path_factory):
    """One real `offline --mode both` run, shared by the tests."""
    out = tmp_path_factory.mktemp("takes")
    code, ev = cli("offline", "--mode", "both", "--input", clip("asl_lightning.webm"), "--out-dir", out,
                   "--name", "t", "--start", 12, "--end", 14)
    assert code == 0, ev
    return ev, json.load(open(out / "t_body.vmtake.json")), json.load(open(out / "t_face.vmtake.json"))


@pytest.fixture(scope="session")
def standing():
    im = cv2.imread(clip("male_full_height_hands.jpg"))
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


@pytest.fixture(scope="session")
def face_frame_rgb():
    """The man lowers his own right eyebrow and closes his own right eye (left in the image)."""
    cap = cv2.VideoCapture(clip("sa_Badly_surprised.webm"))
    for _ in range(51):
        ok, im = cap.read()
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
