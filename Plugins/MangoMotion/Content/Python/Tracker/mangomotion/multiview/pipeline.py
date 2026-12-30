# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Session folder -> take files, calibration.json, quality and advice."""
import os
import threading
import time

import numpy as np

from ..events import emit, status
from ..face import clean_face
from ..offline import VideoReader, load_backend
from ..schema import body_frame, make_take, write_take
from . import calibrate as C
from . import faces, session as SS, solve as S, sync, tracks as T


def _clock(sec):
    return f"{int(sec // 60)}:{int(sec % 60):02d}"


def detect_all(cams, folder, backend, need_face, fps, progress):
    """Run the models over all videos at once. Adds raw, w, h, t to every camera dict."""
    body = [c for c in cams if c["role"] == "body"]
    rt = load_backend("rtmw3d") if body and backend != "mediapipe" else None
    if body and rt is not None and not rt.gpu:
        if backend == "auto":
            status("No NVIDIA GPU available: using MediaPipe, which is less precise")
            rt = None
    done, errors, full, lock = {}, {}, set(), threading.Lock()
    limit = max(fps, 30) * 1.05

    def failed(c, e):
        errors[c["id"]] = str(e) or type(e).__name__
        if T.out_of_memory(e):
            full.add(c["id"])
            errors[c["id"]] = "the PC ran out of memory. Close other programs and process again"

    def one(c):
        try:
            r = VideoReader(c["path"], max_fps=limit)
        except Exception as e:
            failed(c, e)
            return
        w = None
        try:
            isb = c["role"] == "body"
            # without RTMW3D the face mesh is what tells where the head points
            w = T.Watcher(rt, body=isb, face=need_face or rt is None, hands=isb)

            def tick(t):
                with lock:
                    done[c["id"]] = min(t / r.duration, 1) if r.duration else 0
                    progress(sum(done.values()) / len(cams))
            c["raw"], c["w"], c["h"] = T.watch(r, w, tick), r.width, r.height
            t = SS.load_times(folder, c, r.decoded)
            c["t"] = np.array([x["t"] for x in c["raw"]])
            if t is not None and len(r.indices) >= len(c["raw"]):
                c["t"] = t[np.array(r.indices[:len(c["raw"])])]
            for x, tt in zip(c["raw"], c["t"]):
                x["t"] = float(tt)
        except Exception as e:
            import traceback
            traceback.print_exc()
            failed(c, e)
            c.pop("raw", None)
        finally:
            if w:
                w.close()
    th = [threading.Thread(target=one, args=(c,)) for c in cams]
    for x in th:
        x.start()
    for x in th:
        x.join()
    again = [c for c in cams if c["id"] in full]
    if again:
        status("Not enough memory for all videos at once: doing the rest one by one")
    for c in again:
        errors.pop(c["id"], None)
        one(c)
    return errors


def _angles(res):
    """Horizontal direction (degrees) from the performer to each camera; the last pose of a moved camera."""
    mid = np.median(res.P[:, [23, 24]].mean(1), 0) * [1, -1, 1]
    out = {}
    for c, i in zip(res.cams, res.owner):
        d = c.center - mid
        out[i] = float(np.degrees(np.arctan2(d[1], d[0])))
    return out


def judge(views, res):
    """Score 0..100 and tips in plain English."""
    adv, used = [], [v for v in views if v.used]
    ang = _angles(res)
    gap = lambda a, b: abs((ang[a] - ang[b] + 180) % 360 - 180)
    for v in views:
        if not v.used:
            adv.append(f"{v.label} was left out: {v.note}.")
    for v in used:
        for w in v.moved:
            adv.append(f"{v.label} was bumped at {_clock(max(w - res.t0, 0))}. The solver worked around it, but the result there is "
                       "less precise: put the camera on something firm.")
        if v.coverage < .7:
            adv.append(f"{v.label} sees the performer only {100 * v.coverage:.0f} % of the time: move it back or aim it better.")
        size = float(np.median(C.person_size(v.track))) / max(v.h, 1)
        if size < .28:
            adv.append(f"The performer is small in the picture of {v.label}: move it closer.")
        if v.track.step > 1 / 20:
            adv.append(f"{v.label} records only {1 / v.track.step:.0f} pictures per second: use more light or a lower resolution.")
    if len(used) == 2:
        g = gap(used[0].id, used[1].id)
        if g > 140:
            adv.append("The two cameras face each other, which measures depth badly: put them about 90 degrees apart, both seeing "
                       "the front of the performer.")
        elif g < 35:
            adv.append("The two cameras stand close together: put them about 90 degrees apart.")
        else:
            adv.append("A third and fourth camera would help most with hidden arms and with the head.")
    elif len(used) > 2:
        told = set()
        for i, a in enumerate(used):
            for b in used[i + 1:]:
                if gap(a.id, b.id) < 25 and b.id not in told:
                    told.add(b.id)
                    adv.append(f"{b.label} adds little: it stands almost next to {a.label}. Move it further to the side.")
    med = np.median([v.err for v in used])
    for v in used:
        if len(used) > 2 and v.err > 2 * med and v.err > .012:
            adv.append(f"{v.label} is less exact than the others: check its focus, light and that it does not move.")
    if res.scale_source == "estimate":
        adv.append("The size is a guess: enter the height of the performer for exact distances.")
    best = max((np.sin(np.radians(gap(a.id, b.id))) for a in used for b in used if a is not b), default=0)
    err = float(np.mean([v.err for v in used]))
    score = 100 * res.stats["two_views_ratio"] * np.clip(1.2 - err / .025, .2, 1) * (.6 + .4 * best) * \
        {2: .85, 3: .95}.get(len(used), 1.0)
    return int(round(float(np.clip(score, 0, 100)))), adv


def emit_quality(views, score, advice):
    q = {"cameras": [{"id": v.id, "used": bool(v.used), "reproj_px": round(v.reproj_px, 1), "coverage": round(v.coverage, 2),
                      "note": v.note or ("bumped at " + ", ".join(_clock(w) for w in v.moved) if v.moved else "")} for v in views],
         "score": score, "advice": advice}
    emit("quality", **q)
    return q


def run(folder, out_dir, name=None, mode="both", height=None, calibration=None, report=None, fps=30.0, backend="auto",
        foot_lock=True, neutral="auto", gain=1.0, verbose=False):
    begin = time.perf_counter()
    s = SS.load_session(folder)
    name = SS.plain_name(name or s.get("name") or os.path.basename(os.path.abspath(folder)))
    height = height or s["performer_height_cm"]
    cams = s["cameras"]
    body, close = [c for c in cams if c["role"] == "body"], [c for c in cams if c["role"] == "face"]
    want_body, want_face = mode != "face", mode != "body"
    if mode == "face" and close:
        body = []           # the close-up is enough
    if want_body and len(body) < 2:
        raise RuntimeError("At least two cameras that film the whole body are needed. For one video use the normal import.")
    if len(body) > 6:
        raise RuntimeError("At most six body cameras can be used at once.")
    if not body and not close:
        raise RuntimeError("The session has no cameras.")
    known = SS.load_calibration(calibration) if calibration else None
    known_src = None
    if calibration:
        import json
        with open(calibration, encoding="utf-8-sig") as f:
            known_src = json.load(f).get("scale_source")
    busy = body + (close if want_face else [])
    for c in busy:
        if not os.path.isfile(c["path"]):
            raise RuntimeError(f"The video of {c['label']} is missing ({c['file']}).")
    status(f"Looking at {len(busy)} videos")
    last = [0.0]

    def progress(v):
        if v - last[0] >= .01:
            last[0] = v
            emit("progress", value=round(float(v), 3))
    errors = detect_all(busy, folder, backend, want_face, fps,
                        lambda v: progress(.8 * v))
    for c in busy:
        if c["id"] in errors:
            status(f"{c['label']} cannot be read: {errors[c['id']]}")
    seen = time.perf_counter() - begin
    log = status if verbose else (lambda m: None)

    # sound helps when nobody knows when the cameras were started
    ready = [c for c in busy if "raw" in c]
    audio = {}
    if any(c["start"] is None or (c["start_uncertainty"] or 0) > .1 for c in ready) and len(ready) > 1:
        audio = sync.audio_lags([c["path"] for c in ready])
        if audio:
            log(f"sound offsets { {f'{ready[i]['id']}-{ready[j]['id']}': round(v, 3) for (i, j), v in audio.items()} }")
    pos = {c["id"]: i for i, c in enumerate(ready)}

    views, res, files, quality = [], None, [], None
    for c in body:
        if "raw" in c and len(c["raw"]) >= 5:
            views.append(S.View(c["id"], c["label"], T.to_track(c["raw"], c["w"], c["h"], c["t"]), c["w"], c["h"], c["start"],
                                c["start_uncertainty"]))
        else:
            v = S.View(c["id"], c["label"], None, 1, 1, used=False, note=errors.get(c["id"], "the video is empty"))
            views.append(v)
    live = [v for v in views if v.used]
    if body and (want_body or len(live) >= 2):
        status("Working out where the cameras stand")
        loc = {(i, j): audio[(pos[a.id], pos[b.id])] for i, a in enumerate(live) for j, b in enumerate(live)
               if (pos[a.id], pos[b.id]) in audio}
        try:
            res = S.solve(live, fps, height, known, loc, foot_lock, log, lambda v: progress(.8 + .17 * v), known_src)
        except S.Refused:
            if want_body:
                raise
            status("The cameras could not be combined; using the one that sees the face best")
    source = {}
    if res:
        n = len(res.P)
        score, advice = judge(views, res)
        quality = emit_quality(views, score, res.advice + advice)
        k = min(range(len(res.cams)), key=lambda i: (res.cams[i].file_time(res.t0) < 0, abs(
            ((_angles(res)[res.owner[i]]) + 180) % 360 - 180)))
        first = next(c for c in body if c["id"] == res.owner[k])
        source = {"type": "multi", "path": os.path.abspath(first["path"]).replace("\\", "/"), "width": first["w"],
                  "height": first["h"], "start": round(max(float(res.cams[k].file_time(res.t0)), 0.0), 4),
                  "session": os.path.abspath(folder).replace("\\", "/"), "cameras": sorted(set(res.owner)),
                  "scale_source": res.scale_source}
        ids = list(dict.fromkeys(res.owner))
        lastc = {o: c for o, c in zip(res.owner, res.cams)}
        SS.save_calibration(os.path.join(folder, "calibration.json"), ids, [lastc[i] for i in ids],
                            [next(v for v in views if v.id == i).reproj_px for i in ids], res.scale_source)
        if want_body:
            fr = [body_frame(i / fps, res.valid[i], res.P[i], res.conf[i]) for i in range(n)]
            files.append(write_take(os.path.join(out_dir, f"{name}_body.vmtake.json"), make_take("body", fps, fr, source)))
            emit("status", message="body statistics", stats=res.stats)
    if want_face:
        try:
            files.append(_face(res, body, close, audio, pos, fps, source, os.path.join(out_dir, f"{name}_face.vmtake.json"),
                               neutral, gain, log))
        except RuntimeError as e:
            if not files:
                raise
            status(f"face: {e}")
    total = time.perf_counter() - begin
    status(f"Finished in {total:.0f} s ({seen:.0f} s looking at the videos)")
    files = [os.path.abspath(f) for f in files]
    if report:
        SS.write_json(report, {"version": 1, "name": name, "seconds": round(total, 1), "seconds_detection": round(seen, 1),
                               "files": files, "quality": quality, "stats": res.stats if res else None,
                               "scale_source": res.scale_source if res else None,
                               "height_cm": round(res.stature, 1) if res else None,
                               "clocks": [{"id": o, "start": round(c.off, 4), "drift_ppm": round(c.drift * 1e6, 1)}
                                          for o, c in zip(res.owner, res.cams)] if res else None})
    emit("progress", value=1.0)
    emit("done", files=files)
    return files


def _face(res, body, close, audio, pos, fps, source, path, neutral, gain, log):
    close = [c for c in close if "raw" in c]
    if res is None:
        # one camera decides
        cand = close or [c for c in body if "raw" in c]
        if not cand:
            raise RuntimeError("No video with a face could be read.")
        c = max(cand, key=lambda c: sum(r["face"]["box"][2] for r in c["raw"] if r["face"]))
        frames, _ = clean_face(c["raw"], fps, neutral=neutral, gain=gain)
        src = {"type": "video", "path": os.path.abspath(c["path"]).replace("\\", "/"), "width": c["w"], "height": c["h"],
               "start": 0.0}
        return write_take(path, make_take("face", fps, frames, src))
    head = faces.rotators(res.head_R)
    src = []
    if close:
        for c in close:
            i = pos[c["id"]]
            heard = [cam.off + (audio[(pos[o], i)] if (pos[o], i) in audio else -audio[(i, pos[o])])
                     for cam, o in zip(res.cams, res.owner) if (pos[o], i) in audio or (i, pos[o]) in audio]
            # the clock of the solver differs from the session clock by the correction of the body cameras
            shift = [cam.off - b["start"] for cam, o in zip(res.cams, res.owner) for b in body
                     if b["id"] == o and b["start"] is not None]
            start = None if c["start"] is None or not shift else c["start"] + float(np.median(shift))
            fl = [r["face"] for r in c["raw"]]
            off = faces.face_clock(c["t"], fl, res.head_R, res.t0, fps, start, c["start_uncertainty"],
                                   float(np.median(heard)) if heard else None)
            log(f"face camera {c['id']} starts at {off:.3f} s")
            src.append({"t": c["t"] + off, "faces": fl, "front": np.ones(len(fl))})
        got = float(np.mean([f is not None for s in src for f in s["faces"]]))
        if got < .5:
            status(f"The face camera shows a face only {100 * got:.0f} % of the time; the body cameras fill the gaps")
    mid = res.P[:, [7, 8]].mean(1) * [1, -1, 1]
    for cam, o in zip(res.cams, res.owner):
        c = next(b for b in body if b["id"] == o)
        t = cam.session_time(c["t"])
        i = np.clip(np.round((t - res.t0) * fps).astype(int), 0, len(res.P) - 1)
        d = cam.center - mid[i]
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        front = np.clip((res.head_R[i][:, :, 0] * d).sum(1), 0, 1) ** 2
        fl = [r["face"] if f > .12 else None for r, f in zip(c["raw"], front)]
        # next to a close-up the body cameras only fill the moments it misses
        src.append({"t": t, "faces": fl, "front": front, "weight": .1 if close else 1.0})
    frames, share = faces.merge(src, res.t0, len(res.P), fps, head, neutral, gain)
    log(f"face seen by each camera: {np.round(share, 2)}")
    return write_take(path, make_take("face", fps, frames, source))
