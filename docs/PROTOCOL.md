# Mango Motion data contract (v1)

The Python tracker (`Plugins/MangoMotion/Content/Python/Tracker`) turns video into joint positions and face curves.
The C++ part of the plugin solves those into bone rotations and curves. This file is the only
interface between the two.

## Coordinates
Unreal space, centimetres, left-handed: **X forward, Y right, Z up**. The camera is on the +X side looking
along -X, so a person facing the camera faces **+X** and their own right hand is at **+Y**.
From MediaPipe world landmarks (x image-right, y down, z away from camera, metres):
`UE = (-z, -x, -y) * 100`.
Positions include root motion. The ground is Z = 0. The pelvis of the first valid frame has X = Y = 0.
"left"/"right" always mean the performer's own left/right.

## Body joints (75, fixed order)
0-32, the MediaPipe pose landmarks:
nose, left_eye_inner, left_eye, left_eye_outer, right_eye_inner, right_eye, right_eye_outer,
left_ear, right_ear, mouth_left, mouth_right, left_shoulder, right_shoulder, left_elbow, right_elbow,
left_wrist, right_wrist, left_pinky, right_pinky, left_index, right_index, left_thumb, right_thumb,
left_hip, right_hip, left_knee, right_knee, left_ankle, right_ankle, left_heel, right_heel,
left_foot_index, right_foot_index

33-53 left hand and 54-74 right hand, MediaPipe hand order, prefixed `lh_` / `rh_`:
wrist, thumb_cmc, thumb_mcp, thumb_ip, thumb_tip, index_mcp, index_pip, index_dip, index_tip,
middle_mcp, middle_pip, middle_dip, middle_tip, ring_mcp, ring_pip, ring_dip, ring_tip,
pinky_mcp, pinky_pip, pinky_dip, pinky_tip

Hand joints are in the same world space (hand wrist placed on the body wrist). Confidence 0 = not tracked,
and its position must then be ignored.

## Face curves (52)
ARKit blendshape names in lowerCamelCase (`browInnerUp`, `jawOpen`, `eyeBlinkLeft`, ... `tongueOut`), 0..1.
Left/right are the performer's own. `head` = `[pitch, yaw, roll]` in degrees, Unreal FRotator signs,
0 = looking along +X.

## Take file: `*.vmtake.json`
The extension comes from the time when the plugin was called VidMocap. It stays, so that old takes keep working.
```json
{"version":1, "kind":"body", "fps":30.0, "frame_count":2,
 "source":{"type":"video","path":"...","width":1920,"height":1080,"start":0.0},
 "joints":["nose","..."],
 "frames":[{"t":0.0,"valid":true,"p":[x,y,z,x,y,z,"... 225 floats"],"c":["75 floats"]}]}
```
```json
{"version":1, "kind":"face", "fps":30.0, "frame_count":2, "source":{},
 "curves":["browDownLeft","... 52"],
 "frames":[{"t":0.0,"valid":true,"w":["52 floats"],"head":[pitch,yaw,roll]}]}
```
Frames are uniformly spaced at `fps` (variable-rate video is resampled) and `t` starts at 0. Invalid frames
still carry data (held or interpolated) so consumers never see gaps. No NaN/Infinity.

## Live stream: UDP to 127.0.0.1:54321
One JSON datagram per frame and kind:
`{"v":1,"type":"body","seq":1,"t":0.033,"valid":true,"p":[225],"c":[75]}`
`{"v":1,"type":"face","seq":1,"t":0.033,"valid":true,"w":[52],"head":[p,y,r]}`
Positions have at most 2 decimals and weights 4, which keeps a datagram below 8 KB.

## Tracker command line
Which Python to use and from which folder: [PLUGIN.md](PLUGIN.md#the-tracker-installation).
```
python -m mangomotion offline --mode body|face|both --input VIDEO --out-dir DIR [--name NAME] [--fps 30] [--start S] [--end S]
python -m mangomotion live    --mode body|face|both --source 0|VIDEO [--port 54321] [--preview] [--record DIR --name NAME]
python -m mangomotion devices
```
`offline` writes `NAME_body.vmtake.json` / `NAME_face.vmtake.json`.
stdout is machine readable, one JSON object per line:
`{"event":"progress","value":0.42}`, `{"event":"status","message":"..."}`,
`{"event":"done","files":["..."]}`, `{"event":"error","message":"..."}`,
`{"event":"devices","devices":[{"index":0,"name":"..."}]}`.
Exit code 0 = success. `live` stops cleanly when `--stop-file PATH` appears or its stdin closes with `--stdin-stop`.
