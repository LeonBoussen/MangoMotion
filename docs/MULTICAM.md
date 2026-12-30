# Multi-camera contract (v2 addition to PROTOCOL.md)

Goal: a low-budget team puts 1-6 cameras (phones, USB webcams, or ordinary video files) around ONE performer and gets
more accurate animation. Decisions by the product owner: phones join by QR code in the browser (no app); recorded
quality beats live quality; calibration = the performer just moves around (no props); must work with Android first,
iPhone supported by design. Next priorities: better hands/feet/head tilt, export to other software, easy install.
The output is still the v1 take (`*.vmtake.json`), so everything downstream keeps working.

## Session folder
`<takes>/<NAME>/` holds one recording:
```json
session.json
{"version":1,"kind":"session","name":"MyScene","created":"2026-01-01T12:00:00Z","performer_height_cm":178.0,
 "cameras":[{"id":"cam1","label":"Kitchen phone","type":"phone","role":"body","file":"cam1.webm",
   "width":1920,"height":1080,"fps":30.0,"start":0.031,"start_uncertainty":0.02,"times":"cam1.times.json"}]}
```
- `type`: phone | usb | file. `role`: body | face (face = close-up camera, never used for body triangulation).
- `start`: time of the file's first frame on the shared session clock, seconds; `start_uncertainty` in seconds,
  `null` start = unknown (solver must find it). Clock sync is an estimate: the solver always refines it from motion.
- `times`: optional JSON `{"t":[...]}`: capture time of every frame relative to the first frame. Otherwise use the file's PTS.
- `file` and `times` are plain names inside the session folder. Reject anything with a path separator.
- Image size is after rotation, as the video decodes upright. `performer_height_cm` may be null (then scale is estimated).
```json
calibration.json (written by the solver, reusable while the cameras have not moved)
{"version":1,"scale_source":"height|calibration|estimate","cameras":[{"id":"cam1","width":1920,"height":1080,
  "f":1450.2,"cx":960,"cy":540,"k1":0.0,"R":[9 floats, row major],"t":[x,y,z],"reproj_px":3.1}]}
```
World = PROTOCOL.md space (UE cm, Z up, left-handed). `x_cam = R * X_world + t` with OpenCV camera axes (x right, y down, z forward).

## Commands (each lives in `Plugins/MangoMotion/Content/Python/Tracker/mangomotion/cli_<name>.py` with `add_args(parser)` and `run(args)`; keep top-level imports light)
```
python -m mangomotion studio  --takes-dir DIR [--port 8443] [--control-port 0] [--stop-file F] [--stdin-stop] [--host IP]
python -m mangomotion session --out DIR --name NAME [--height CM] [--face FILE] VIDEO VIDEO ...     (ordinary videos -> session folder)
python -m mangomotion multi   --session DIR --out-dir DIR [--name NAME] [--mode body|face|both] [--height CM] [--calibration FILE] [--report FILE]
python -m mangomotion export  --take FILE [--take FILE] --out FILE.bvh
python -m mangomotion doctor  [--fix]
```
stdout events as in PROTOCOL.md. `multi` also emits
`{"event":"quality","cameras":[{"id","used":true,"reproj_px":3.1,"coverage":0.93,"note":""}],"score":0..100,"advice":["plain English tips"]}`.

## Studio server (used by phones, the PC browser page, and the Unreal panel)
Prints once ready: `{"event":"studio","control":"http://127.0.0.1:PORT","token":"...","operator_url":"http://127.0.0.1:PORT/?token=...","join_url":"https://192.168.1.10:8443/j/CODE","qr_png":"C:/.../qr.png"}`.
Phones use HTTPS on the LAN (browsers only give camera access to secure pages). Control is a second listener on 127.0.0.1 only.
Every control call needs header `X-MangoMotion-Token`. JSON in and out:
```
GET  /api/state -> {"recording":false,"session":null,"join_url":"...","elapsed":0.0,"cameras":[{"id","label","type","role","connected":true,
       "ready":true,"recording":false,"battery":0.8,"width","height","fps","sync_ms":4.0,"upload":1.0,"error":null,"thumb":"/api/thumb/cam1"}],
       "last_session":{"name","path","complete":true,"warnings":[]}}
GET  /api/thumb/{id} -> JPEG     GET /api/qr.png -> PNG     GET /api/usb -> {"devices":[{"index":0,"name":"..."}]}
POST /api/usb {"index":0,"enabled":true}
POST /api/camera {"id":"cam1","label":"Left","role":"body"}      POST /api/camera/remove {"id":"cam1"}
POST /api/record/start {"name":"MyScene","height_cm":178}  -> {"ok":true} or {"ok":false,"error":"plain English"}
POST /api/record/stop  -> {"ok":true}; then poll state until last_session.complete
POST /api/shutdown
```
Phones record locally at full quality with MediaRecorder and upload chunks while recording, so a Wi-Fi hiccup never loses footage.
