"""Left/right and rotation signs, checked on real pictures and their mirror images."""
import cv2
import numpy as np
import pytest

from mangomotion import detect, geometry as G
from mangomotion.schema import CURVES, J


def mirrored(rgb):
    return rgb[:, ::-1].copy()


def test_pose_handedness(standing):
    p, m = (detect.Pose("full")(im, 0) for im in (standing, mirrored(standing)))
    P, M = G.cam_to_ue(p["world"]), G.cam_to_ue(m["world"])
    for X in (P, M):
        assert X[J["right_shoulder"], 1] > X[J["left_shoulder"], 1] + 15     # own right = +Y
        assert X[J["nose"], 0] > X[[7, 8], 0].mean() + 3                      # faces +X
        assert X[J["nose"], 2] > X[J["left_hip"], 2] + 40 > X[J["left_ankle"], 2] + 80
    # he stretches out his right arm low; the mirror image shows a left arm doing that
    assert P[J["right_wrist"], 2] < P[J["left_wrist"], 2] - 8
    assert M[J["left_wrist"], 2] < M[J["right_wrist"], 2] - 8


def test_hands_match_side(standing):
    for im in (standing, mirrored(standing)):
        pose = detect.Pose("full")(im, 0)
        h, w = im.shape[:2]
        f = G.focal_px(w, h, 60)
        ppm = f / detect.root_of(pose, f, w, h)[2]
        for side, wr in (("left", 15), ("right", 16)):
            H, conf, uv = detect.Hand(side)(im, pose, ppm)
            assert conf > 0.3 and np.linalg.norm(uv[0] - pose["uv"][wr]) < 0.14 * ppm
            assert 0.1 < np.linalg.norm(H[12]) < 0.25
            # the 3D fingers point the way they do in the picture
            assert H[9, :2] @ (uv[9] - uv[0]) > 0


def test_face_sides_and_mirror(face_frame_rgb):
    a, b = (detect.Face()(im) for im in (face_frame_rgb, mirrored(face_frame_rgb)))
    A, B = dict(zip(CURVES, a["w"])), dict(zip(CURVES, b["w"]))
    assert A["browDownRight"] > A["browDownLeft"] + 0.3 and A["eyeBlinkRight"] > A["eyeBlinkLeft"] + 0.1
    assert B["browDownLeft"] > B["browDownRight"] + 0.3 and B["eyeBlinkLeft"] > B["eyeBlinkRight"] + 0.1
    assert np.allclose(a["head"], b["head"] * [1, -1, -1], atol=4)
    assert A["tongueOut"] == 0


@pytest.mark.parametrize("deg", [20, -20])
def test_head_roll_sign(face_frame_rgb, deg):
    """Turning the picture clockwise tips the head towards image-right = the performer's own left: roll goes down."""
    h, w = face_frame_rgb.shape[:2]
    R = cv2.getRotationMatrix2D((w / 2, h / 2), -deg, 1)  # OpenCV: negative = clockwise
    rot = cv2.warpAffine(face_frame_rgb, R, (w, h))
    d = detect.Face()(rot)["head"][2] - detect.Face()(face_frame_rgb)["head"][2]
    assert abs(d + deg) < 6
