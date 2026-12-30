# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Machine-readable stdout: one JSON object per line. Everything else goes to stderr."""
import json
import os
import sys
import threading

_lock = threading.Lock()
_out = None


def capture_stdout():
    """Keep the real stdout for events and send native library chatter on fd 1 to stderr."""
    global _out
    if _out is None:
        sys.stdout.flush()
        _out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
        os.dup2(2, 1)


def emit(event, **kw):
    line = json.dumps({"event": event, **kw}, ensure_ascii=True)
    with _lock:
        out = _out or sys.stdout
        try:
            out.write(line + "\n")
            out.flush()
        except (OSError, ValueError):
            pass  # the parent closed the pipe


def status(message):
    emit("status", message=message)
