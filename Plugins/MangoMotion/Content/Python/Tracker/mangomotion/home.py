# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Where the tracker is installed (docs/PLUGIN.md). This package itself sits in the plugin folder, which is never written to."""
import json
import os
import sys

TRACKER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.normpath(os.path.join(TRACKER, "..", "..", ".."))


def home():
    """The folder with venv, models and ready.json."""
    return os.path.normpath(os.environ.get("MANGOMOTION_HOME") or os.path.dirname(os.path.abspath(sys.prefix)))


def read_json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ready():
    return read_json(os.path.join(home(), "ready.json"))


def lock_file(gpu=None):
    gpu = ready().get("gpu") if gpu is None else gpu
    return os.path.join(TRACKER, "requirements_gpu.lock" if gpu else "requirements.lock")
