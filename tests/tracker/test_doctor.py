import json
import os
import re

import pytest
from conftest import ROOT, cli

from mangomotion import cli_doctor as D

EXE = r"C:\App Folder\python.exe"
HEAD = "v2.33|Action={}|Active=TRUE|Dir=In|Protocol=6|"
OURS = HEAD.format("Allow") + f"Profile=Private|LPort=8443|RA4=LocalSubnet|RA6=LocalSubnet|App={EXE}|Name=MangoMotion phones|"


def rule(action="Allow", rest=""):
    return HEAD.format(action) + rest


@pytest.mark.parametrize("rules,profile,want", [
    ([OURS], "Private", "allow"),
    ([OURS], "Public", None),
    ([OURS.replace("TRUE", "FALSE", 1)], "Private", None),
    ([OURS.replace("8443", "8444")], "Private", None),
    ([OURS.replace("LPort=8443", "LPort2_10=8000-9000")], "Private", "allow"),
    ([OURS.replace("Protocol=6", "Protocol=17")], "Private", None),
    ([OURS, rule("Block", f"App={EXE.lower()}|Name=python|")], "Private", "block"),
    ([OURS, rule("Block", r"App=C:\other\python.exe|")], "Private", "allow"),
    ([rule("Allow", "LPort=8443|Svc=foo|"), rule("Allow", "Name=anything|"), "", "nonsense"], "Private", None),
])
def test_firewall_rules(rules, profile, want):
    assert D.judge(rules, EXE, 8443, profile) == want


def test_firewall_advice(monkeypatch):
    net = {"name": "Home", "category": "Public", "ips": ["10.0.0.2"]}
    monkeypatch.setattr(D, "lan", lambda info: ("10.0.0.2", net))
    assert "Private" in D.check_firewall({}, [OURS], EXE)["fix"]
    assert "allow_phones" in D.check_firewall({}, [], EXE)["fix"]
    assert D.check_network({})["level"] == "warn"
    net["category"] = "Private"
    assert D.check_firewall({}, [OURS], EXE)["ok"] and D.check_network({})["ok"]


def test_damaged_model_is_found_and_not_replaced_by_junk(tmp_path, monkeypatch):
    (tmp_path / "m.task").write_bytes(b"junk")
    listing = tmp_path / "models.json"
    listing.write_text(json.dumps({"models": [{"file": "m.task", "sha256": "0" * 64, "gpu": False, "url": "https://x"}]}))
    assert "damaged" in D.check_models(False, tmp_path, listing)["message"]
    monkeypatch.setattr(D, "_download", lambda m, p: (_ for _ in ()).throw(OSError("no internet")))
    assert D.check_models(True, tmp_path, listing)["level"] == "error"
    assert (tmp_path / "m.task").read_bytes() == b"junk"


def test_models_list_matches_the_code():
    from mangomotion import detect, rtmw3d
    listed = {m["file"]: m for m in json.load(open(os.path.join(ROOT, "models.json")))["models"]}
    assert {os.path.basename(v) for v in detect.MODELS.values()} | {os.path.basename(rtmw3d.PATH)} == set(listed)
    assert listed["rtmw3d-x.onnx"]["sha256"] == rtmw3d.SHA256
    assert all(m["url"].startswith("https://") and re.fullmatch("[0-9a-f]{64}", m["sha256"]) for m in listed.values())


def test_requirements_are_locked():
    for name in ("requirements", "requirements_gpu"):
        lock = D.wanted(os.path.join(ROOT, name + ".lock"))
        for pkg, ver in D.wanted(os.path.join(ROOT, name + ".txt")).items():
            assert lock.get(pkg) == ver, f"{pkg}: run tools\\update_locks.bat"


def test_leftovers_ignore_self_and_count_launcher_once():
    p = [{"pid": 1, "parent": 0, "cmd": "python -m mangomotion doctor"}, {"pid": 2, "parent": 1, "cmd": "python -m mangomotion doctor"},
         {"pid": 5, "parent": 9, "cmd": '"x y" -m mangomotion live'}, {"pid": 6, "parent": 5, "cmd": "python -m mangomotion live"},
         {"pid": 7, "parent": 9, "cmd": "python other.py"}]
    assert [x["pid"] for x in D.leftovers(p, 2)] == [5]


def test_event():
    code, ev = cli("doctor")
    assert code == 0 and len(ev) == 1 and ev[0]["event"] == "doctor"
    ids = [c["id"] for c in ev[0]["checks"]]
    assert ids == list(D.TITLES)
    for c in ev[0]["checks"]:
        assert set(c) == {"id", "ok", "level", "message", "fix"} and c["ok"] == (c["level"] in ("ok", "info"))
        assert "did not work" not in c["message"], c


def test_block_rule_with_a_folder_link(tmp_path):
    """uv reaches Python through a folder link; a block rule made for that path also counts."""
    real = tmp_path / "cpython-3.12.15"
    real.mkdir()
    (real / "python.exe").write_bytes(b"")
    link = tmp_path / "cpython-3.12"
    if os.system(f'mklink /J "{link}" "{real}" >nul 2>&1'):
        pytest.skip("no folder links here")
    exe = os.path.realpath(real / "python.exe")
    ours = OURS.replace(EXE, exe)
    assert D.judge([ours], exe, 8443, "Private") == "allow"
    assert D.judge([ours, rule("Block", rf"Profile=Private|App={link}\python.exe|")], exe, 8443, "Private") == "block"
