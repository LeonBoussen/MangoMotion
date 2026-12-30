"""The rules of tools/check_package.ps1, on a package made of the real files and small stand-ins for the DLLs."""
import json
import os
import shutil
import subprocess
import sys

import pytest
from conftest import REPO

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
CPP = "// Copyright 2026 Leon Boussen. All Rights Reserved.\n"


@pytest.fixture
def package(tmp_path):
    p = tmp_path / "MangoMotion"
    shutil.copytree(os.path.join(REPO, "Plugins", "MangoMotion", "Content", "Python", "Tracker"), p / "Content" / "Python" / "Tracker", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(REPO, "Plugins", "MangoMotion", "Config"), p / "Config")
    (p / "Content" / "Python" / "init_unreal.py").write_text(CPP.replace("//", "#"))
    for m in ("MangoMotion", "MangoMotionEditor"):
        (p / "Source" / m).mkdir(parents=True)
        (p / "Source" / m / f"{m}.Build.cs").write_text(CPP)
    (p / "MangoMotion.uplugin").write_text(json.dumps({"VersionName": "1.0", "EngineVersion": "5.8.0"}))
    return p


def binaries(p):
    (p / "Binaries" / "Win64").mkdir(parents=True)
    for n in ("LICENSE", "THIRD_PARTY.md", "README.txt", "Binaries/Win64/UnrealEditor.modules", "Binaries/Win64/UnrealEditor-MangoMotion.dll", "Binaries/Win64/UnrealEditor-MangoMotionEditor.dll"):
        (p / n).write_text("x")


def check(p, *args):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(REPO, "tools", "check_package.ps1"), "-Dir", str(p), *args],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert r.returncode == bool(r.stdout.strip()), r.stdout + r.stderr
    return r.stdout


def test_good_packages(package):
    assert check(package, "-Store") == ""
    binaries(package)
    assert check(package) == ""
    out = check(package, "-Store")
    assert "Binaries - not in the store" in out and "LICENSE - Fab" in out and "THIRD_PARTY.md - Fab" in out


def test_problems_are_found(package):
    secret = "SecurityToken" + "=0123ABCD"
    files = {"Source/MangoMotion/NoCopyright.cpp": "int a;", "Source/tool.py": CPP.replace("//", "#"), "Content/bad-name.txt": "x", "Content/Hero.uasset": "x", "Content/setup.exe": "x",
             "Config/Token.ini": secret, "Config/Me.ini": "Path=C:" + "\\Users\\somebody\\x", "Content/Python/__pycache__/a.txt": "x", "Content/take.vmtake.json": "{}",
             "Content/" + "d" * 60 + "/" + "e" * 60 + "/" + "f" * 40 + ".txt": "x", "Intermediate/a.txt": "x"}
    for n, t in files.items():
        (package / n).parent.mkdir(parents=True, exist_ok=True)
        (package / n).write_text(t)
    (package / "Config" / "Wide.ini").write_bytes(secret.encode("utf-16-le"))
    (package / "MangoMotion.uplugin").write_text(json.dumps({"VersionName": "1.0"}))
    out = check(package, "-Store")
    for n in (*files, "Config/Wide.ini", "EngineVersion must be 5.8.0"):
        assert n in out, n


def test_files_that_git_does_not_know(package, tmp_path):
    files = [os.path.relpath(os.path.join(d, f), package).replace(os.sep, "/") for d, _, fs in os.walk(package) for f in fs]
    (tmp_path / "list.txt").write_text("\n".join(files))
    assert check(package, "-Store", "-Tracked", str(tmp_path / "list.txt")) == ""
    (package / "Config" / "New.ini").write_text("x")
    assert "Config/New.ini - git does not know this file" in check(package, "-Store", "-Tracked", str(tmp_path / "list.txt"))
