# How the plugin is put together

`Plugins/MangoMotion` is complete: copy that folder into `YourProject/Plugins` and enable it. Everything else in this repository is for developers.

| Path | What |
|---|---|
| `Plugins/MangoMotion/` | the plugin: `Source`, `Content/Python` (MCP tools), `Resources`, `Config` |
| `Plugins/MangoMotion/Content/Python/Tracker/` | `mangomotion` Python package, `setup.ps1`, `models.json`, `requirements.lock`, `requirements_gpu.lock`. Read only at run time: the plugin may sit in Program Files |
| `MocapStudio/` | Blueprint-only test project; loads the plugin through `AdditionalPluginDirectories` |
| `tests/tracker/`, `tools/`, `tools/dev/` | tests, build and packaging, maintainer checks |

## The tracker installation
Python, its packages and the models (about 1 GB, 4 GB with the GPU model) are installed **once per PC**, outside every project, in a folder that the user picks.

```
<home>\venv\Scripts\python.exe    Python 3.12 with the packages
<home>\python\  <home>\tools\     private Python, uv, temporary files
<home>\models\                    model files
<home>\ready.json                 {"schema":1,"lock":"<SHA-256 of the lock file that was installed>","gpu":false}
```

`%LOCALAPPDATA%\MangoMotion\install.json` = `{"schema":1,"home":"D:/MangoMotion"}` says where. It is written last, so it exists only after a
complete setup. Finding `<home>`: 1. environment variable `MANGOMOTION_HOME`, 2. project setting *Tracker folder* when filled in, 3. `install.json`.
Not found, `python.exe` missing, or `lock` differs from the plugin's own `requirements.lock` / `requirements_gpu.lock` (by `gpu`): setup is needed.

**Run:** `<home>\venv\Scripts\python.exe -B -u -m mangomotion <command>` with the working folder `Plugins/MangoMotion/Content/Python/Tracker`. Python itself takes
`<home>` from `MANGOMOTION_HOME`, otherwise the parent of `sys.prefix`. Nothing is ever written into the plugin folder.

**Install:** `powershell -NoProfile -ExecutionPolicy Bypass -File Content\Python\Tracker\setup.ps1 -Dir <home> [-Gpu] [-Python <python.exe>] [-Json]`. `-Python` uses the
user's own Python 3.12 instead of downloading one. With `-Json` stdout has only one JSON
object per line:
- `{"event":"step","index":2,"count":5,"message":"Packages"}`
- `{"event":"progress","value":0.42}` (0 to 1, for the whole setup, never goes down)
- `{"event":"done","home":"D:/MangoMotion"}`, exit code 0
- `{"event":"error","message":"what is wrong","fix":"what to do"}`, exit code 1

Killing it is safe: a next run continues.

## Rules of Epic's store (Fab)
These shape the folder: Python files only below `Content/Python`; file names with only letters, digits and underscores; the first line of each source file is
`// Copyright 2026 Leon Boussen. All Rights Reserved.` (the MIT licence in `LICENSE` still applies); no `.exe`, `Binaries` or `Intermediate` in the
store package; nothing is downloaded or started without a click.
