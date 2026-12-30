"""setup.ps1 with small stand-ins for the downloads (MANGOMOTION_SETUP_FAKE), and where the tracker looks for its installation."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from conftest import ROOT

from mangomotion import cli_doctor as D, home as H

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
MODELS = {m["file"]: m for m in json.load(open(os.path.join(ROOT, "models.json")))["models"]}


def lock_hash(gpu=False):
    with open(os.path.join(ROOT, "requirements_gpu.lock" if gpu else "requirements.lock"), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Setup:
    def __init__(self, tmp):
        self.tmp, self.app = tmp, tmp / "appdata"
        self.app.mkdir()
        self.env = {k: v for k, v in os.environ.items() if k != "MANGOMOTION_HOME"} | {"LOCALAPPDATA": str(self.app), "MANGOMOTION_SETUP_FAKE": "1"}

    def start(self, *args, script=None):
        return subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script or os.path.join(ROOT, "setup.ps1"), *map(str, args)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=self.env)

    def run(self, *args, **kw):
        p = self.start(*args, "-Json", **kw)
        out = p.communicate(timeout=60)[0].decode("ascii")       # one JSON object per line and nothing else, also not on stderr
        return p.returncode, [json.loads(x) for x in out.splitlines()]

    def install(self):
        f = self.app / "MangoMotion" / "install.json"
        return json.loads(f.read_bytes()) if f.exists() else None


@pytest.fixture
def setup():        # pytest's own folders are too long for a place to install something
    with tempfile.TemporaryDirectory(prefix="mm") as d:
        yield Setup(Path(os.path.realpath(d)))


def test_events_and_files(setup):
    home = setup.tmp / "My Tracker"
    code, ev = setup.run("-Dir", home)
    assert code == 0 and ev[-1] == {"event": "done", "home": home.as_posix()}
    steps = [e for e in ev if e["event"] == "step"]
    assert [e["index"] for e in steps] == [1, 2, 3, 4, 5] and all(e["count"] == 5 and e["message"] for e in steps)
    prog = [e["value"] for e in ev if e["event"] == "progress"]
    assert prog == sorted(set(prog)) and prog[0] >= 0 and prog[-1] == 1
    assert json.loads((home / "ready.json").read_bytes()) == {"schema": 1, "lock": lock_hash(), "gpu": False}
    assert setup.install() == {"schema": 1, "home": home.as_posix()}
    assert sorted(os.listdir(home / "models")) == sorted(f for f, m in MODELS.items() if not m["gpu"])


def test_gpu_stays_and_dir_is_remembered(setup):
    home = setup.tmp / "t"
    assert setup.run("-Dir", home, "-Gpu")[0] == 0
    code, ev = setup.run()      # a repair: no folder, no -Gpu
    assert code == 0 and ev[-1]["home"] == home.as_posix()
    assert json.loads((home / "ready.json").read_bytes()) == {"schema": 1, "lock": lock_hash(True), "gpu": True}


def test_other_files_are_not_mixed(setup):
    home = setup.tmp / "photos"
    home.mkdir()
    (home / "cat.jpg").write_text("x")
    code, ev = setup.run("-Dir", home)
    assert code == 0 and ev[-1]["home"] == (home / "MangoMotion").as_posix() and sorted(os.listdir(home)) == ["MangoMotion", "cat.jpg"]
    shutil.rmtree(home / "MangoMotion")
    (home / "MangoMotion").mkdir()
    (home / "MangoMotion" / "dog.jpg").write_text("x")
    code, ev = setup.run("-Dir", home)
    assert code == 1 and ev[-1]["event"] == "error" and os.listdir(home / "MangoMotion") == ["dog.jpg"]


def test_models_put_there_beforehand(setup):
    (setup.tmp / "a" / "models").mkdir(parents=True)
    (setup.tmp / "a" / "models" / "hand_landmarker.task").write_text("x")
    assert setup.run("-Dir", setup.tmp / "a")[1][-1]["home"] == (setup.tmp / "a").as_posix()


@pytest.mark.parametrize("bad", ("relative", r"\\server\share\x", "Zoë", "x" * 120, "PLUGIN", "NONE", "OPTION"))
def test_bad_folders(setup, bad):
    args = {"relative": ["-Dir", "some\\folder"], "PLUGIN": ["-Dir", os.path.join(ROOT, "x")], "NONE": [], "OPTION": ["-Dir", setup.tmp / "a", "-Nonsense"]}.get(
        bad, ["-Dir", bad if bad.startswith("\\") else setup.tmp / bad])
    code, ev = setup.run(*args)
    assert code == 1 and ev[-1]["event"] == "error" and ev[-1]["message"] and ev[-1]["fix"]
    assert setup.install() is None and not os.path.exists(os.path.join(ROOT, "x"))


def test_killed_and_run_again(setup):
    home = setup.tmp / "k"
    setup.env["MANGOMOTION_SETUP_FAKE"] = "3000"
    p = setup.start("-Dir", home, "-Json")
    for line in p.stdout:
        if json.loads(line).get("index") == 4:
            break
    second = setup.run("-Dir", home)
    p.kill()
    p.communicate()
    assert second[0] == 1 and "Another setup" in second[1][-1]["message"]
    assert setup.install() is None and not (home / "ready.json").exists()
    setup.env["MANGOMOTION_SETUP_FAKE"] = "1"
    # the download of a killed setup may still run
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    ticks = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {child.pid}).StartTime.Ticks"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
    (home / "tools" / "child.txt").write_text(f"{child.pid} {ticks}")
    try:
        assert setup.run("-Dir", home)[0] == 0 and child.wait(5) != 0
    finally:
        child.kill()
    assert setup.install()["home"] == home.as_posix()


def test_read_only_plugin(setup):
    plugin = setup.tmp / "plugin" / "Content" / "Python" / "Tracker"
    plugin.mkdir(parents=True)
    for f in ("setup.ps1", "models.json", "requirements.lock", "requirements_gpu.lock"):
        shutil.copy(os.path.join(ROOT, f), plugin / f)
        os.chmod(plugin / f, 0o444)
    subprocess.run(["icacls", str(plugin), "/deny", f"{os.environ['USERNAME']}:(WD,AD)"], check=True, capture_output=True)
    try:
        assert setup.run("-Dir", setup.tmp / "r", script=str(plugin / "setup.ps1"))[0] == 0
        assert len(os.listdir(plugin)) == 4
    finally:
        subprocess.run(["icacls", str(plugin), "/remove:d", os.environ["USERNAME"]], check=True, capture_output=True)
        for f in os.listdir(plugin):
            os.chmod(plugin / f, 0o666)


def test_text_for_people(setup):
    p = setup.start("-Dir", setup.tmp / "p")
    out = p.communicate(timeout=60)[0].decode("ascii", "replace")
    assert p.returncode == 0 and "[3/5] Packages" in out and "ready" in out and '{"event"' not in out


def test_own_python(setup):
    home = setup.tmp / "o"
    base = os.path.join(sys.base_prefix, "python.exe")
    assert setup.run("-Dir", home, "-Python", base)[0] == 0
    assert json.loads((home / "mangomotion-setup.json").read_bytes())["python"] == base
    code, ev = setup.run("-Dir", home, "-Python", os.path.join(os.environ["SystemRoot"], "System32", "whoami.exe"))
    assert code == 1 and "Python" in ev[-1]["message"]


# ---- looking up the installation

def test_home(monkeypatch, tmp_path):
    monkeypatch.setenv("MANGOMOTION_HOME", str(tmp_path) + "/")
    assert H.home() == str(tmp_path)
    monkeypatch.delenv("MANGOMOTION_HOME")
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "inst" / "venv"))
    assert H.home() == str(tmp_path / "inst")


def test_doctor_checks_the_home(monkeypatch, tmp_path):
    monkeypatch.setenv("MANGOMOTION_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "app"))
    assert D.check_home()["level"] == "error"
    for data, want in (("junk", "error"), ("[]", "error"), ({"lock": "0" * 64}, "error"), ({"lock": lock_hash(True)}, "error"), ({"lock": lock_hash()}, "ok"),
                       ({"lock": lock_hash(True).upper(), "gpu": True}, "ok")):
        (tmp_path / "ready.json").write_text(data if isinstance(data, str) else json.dumps(data))
        assert D.check_home()["level"] == want, data
    (tmp_path / "app" / "MangoMotion").mkdir(parents=True)
    (tmp_path / "app" / "MangoMotion" / "install.json").write_text('{"schema":1,"home":"D:/Elsewhere"}')
    assert D.check_home()["level"] == "info"


def test_doctor_finds_the_compiled_plugin(tmp_path):
    plugin = tmp_path / "Game" / "Plugins" / "MangoMotion"
    (plugin / "Source").mkdir(parents=True)
    assert "nothing to check" in D.check_plugin({}, str(plugin))["message"]
    (plugin / "MangoMotion.uplugin").write_text("{}")
    assert D.check_plugin({}, str(plugin))["level"] == "info"        # no Unreal here, so it does not matter
    ue = tmp_path / "UE" / "Engine" / "Build"
    ue.mkdir(parents=True)
    (ue / "Build.version").write_text('{"CompatibleChangelist": 5}')
    info = {"unreal": str(tmp_path / "UE")}
    assert D.check_plugin(info, str(plugin))["level"] == "warn"
    for base in (tmp_path / "Game" / "Test", plugin):       # DLLs of a project next to Plugins, then the plugin's own, which win
        folder = base / "Binaries" / "Win64"
        folder.mkdir(parents=True)
        (base / "Test.uproject").write_text("{}")
        names = {n: f"UnrealEditor-{n}.dll" for n in ("MangoMotion", "MangoMotionEditor")}
        for n in names.values():
            (folder / n).write_text("")
        (folder / "UnrealEditor.modules").write_text(json.dumps({"BuildId": "5" if base != plugin else "6", "Modules": names}))
        assert D.check_plugin(info, str(plugin))["level"] == ("ok" if base != plugin else "warn")
