import os
import shutil

import pytest

from mangomotion import detect


def fake_download(content):
    def get(url, path):
        with open(path, "wb") as f:
            f.write(content)
    return get


def test_folder_with_accents(tmp_path, monkeypatch, standing):
    folder = tmp_path / "Zoë ünï" / "models"
    folder.mkdir(parents=True)
    for f in ("pose_landmarker_full.task", "hand_landmarker.task", "face_landmarker.task"):
        shutil.copy(os.path.join(detect.MODEL_DIR, f), folder / f)
    monkeypatch.setattr(detect, "MODEL_DIR", str(folder))
    monkeypatch.setattr(detect.urllib.request, "urlretrieve", lambda *a: pytest.fail("must not download"))
    pose, hand, face = detect.Pose("full"), detect.Hand("left"), detect.Face()
    try:
        assert pose(standing, 0.0) is not None
    finally:
        for d in (pose, hand, face):
            d.close()


def test_wrong_download_is_refused_and_deleted(tmp_path, monkeypatch):
    monkeypatch.setattr(detect, "MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(detect.urllib.request, "urlretrieve", fake_download(b"not a model"))
    with pytest.raises(RuntimeError, match="checksum"):
        detect.model_bytes("hand")
    assert os.listdir(tmp_path) == []


def test_damaged_file_is_replaced(tmp_path, monkeypatch):
    with open(os.path.join(detect.MODEL_DIR, "face_landmarker.task"), "rb") as f:
        good = f.read()
    monkeypatch.setattr(detect, "MODEL_DIR", str(tmp_path))
    (tmp_path / "face_landmarker.task").write_bytes(good[:1000])
    monkeypatch.setattr(detect.urllib.request, "urlretrieve", fake_download(good))
    assert detect.model_bytes("face") == good
    assert os.listdir(tmp_path) == ["face_landmarker.task"]
    assert (tmp_path / "face_landmarker.task").read_bytes() == good
