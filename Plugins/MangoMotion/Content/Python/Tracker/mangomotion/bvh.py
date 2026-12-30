# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Body take -> BVH skeleton animation.

BVH space: centimetres, Y up, right-handed, the performer faces +Z with the left side at +X. The rest pose (all
rotations zero) is a T-pose: arms along +-X with the palms down, legs along -Y, feet pointing to +Z. The root OFFSET is
zero and its position channels are absolute, because programs disagree about adding the two together."""
from collections import namedtuple

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.spatial.transform import Rotation

from .schema import J, LH, RH

X, Y, Z = np.eye(3)
NOSE_DROP = np.radians(4.0)  # the nose tip sits this far below the ears when the head is level (as in the plugin)
FINGERS = (("Thumb", (1, 2, 3, 4)), ("Index", (5, 6, 7, 8)), ("Middle", (9, 10, 11, 12)),
           ("Ring", (13, 14, 15, 16)), ("Pinky", (17, 18, 19, 20)))
Joint = namedtuple("Joint", "name parent offset end")  # end = end site offset or None


def to_bvh(p):
    """Unreal (X forward, Y right, Z up, left-handed) -> BVH space."""
    p = np.asarray(p, float)
    return np.stack([-p[..., 1], p[..., 2], p[..., 0]], -1)


def _norm(v):
    return np.linalg.norm(v, axis=-1, keepdims=True)


def _unit(v, fallback=Y):
    n = _norm(v)
    return np.where(n > 1e-6, v / np.maximum(n, 1e-6), fallback)


def _len(v):
    return float(np.median(np.linalg.norm(v, axis=-1)))


def _mul(R, v):
    return np.einsum("...ij,...j->...i", R, v)


def _basis(a, s):
    """Orthonormal columns: a, s made perpendicular to a, a x s."""
    a = _unit(a)
    s = s - a * (s * a).sum(-1, keepdims=True)
    spare = np.where(np.abs(a[..., :1]) < 0.8, X, Y)  # only when s is parallel to a
    s = np.where(_norm(s) > 1e-5, s, spare - a * (spare * a).sum(-1, keepdims=True))
    s = _unit(s)
    return np.stack([a, s, np.cross(a, s)], -1)


def frame(a, s, a0, s0):
    """Rotations that turn rest direction a0 exactly to a, and s0 to s as well as possible."""
    return _basis(a, s) @ _basis(np.asarray(a0, float), np.asarray(s0, float)).T


def swing(a, b):
    """Shortest rotations from unit vector(s) a to unit vectors b."""
    a = np.broadcast_to(a, b.shape)
    v, c = np.cross(a, b), (a * b).sum(-1)[..., None, None]
    K = np.zeros(b.shape[:-1] + (3, 3))
    K[..., 0, 1], K[..., 0, 2], K[..., 1, 2] = -v[..., 2], v[..., 1], -v[..., 0]
    K -= np.swapaxes(K, -1, -2).copy()
    return np.eye(3) + K + K @ K / np.maximum(1 + c, 1e-3)


def turn(R, axis, angle):
    """Rotate R by angle (T,) about the world axes (T,3)."""
    return Rotation.from_rotvec(axis * angle[:, None]).as_matrix() @ R


def blend(A, B, w):
    """Shortest-path interpolation from A to B, w (T,) or a number."""
    d = Rotation.from_matrix(np.swapaxes(A, -1, -2) @ B).as_rotvec()
    return A @ Rotation.from_rotvec(d * np.broadcast_to(w, len(A))[:, None]).as_matrix()


def smoothstep(x, lo, hi):
    x = np.clip((x - lo) / (hi - lo), 0, 1)
    return x * x * (3 - 2 * x)


def smooth_angle(cs, w, fps, prior=0.01):
    """Weighted average over time of the unit vectors cs (T,2). Where nothing was observed the neighbours in time decide,
    and without neighbours the angle returns to 0. Working on vectors avoids 360 degree jumps."""
    v = cs * w[:, None]
    out = gaussian_filter1d(v, 0.07 * fps, axis=0, mode="nearest") \
        + 0.05 * gaussian_filter1d(v, 0.5 * fps, axis=0, mode="nearest")
    out[:, 0] += prior
    return np.arctan2(out[:, 1], out[:, 0])


def calm(R, fps, limit=900.0):
    """Take the edge off rotations faster than a person can move (degrees/s): detection jumps of the tracker. Frames
    away from such a jump are left alone."""
    for sigma in (0.05, 0.08, 0.12):
        q = Rotation.from_matrix(R).as_quat()
        flip = np.cumprod(np.concatenate([[1.0], np.where((q[1:] * q[:-1]).sum(1) < 0, -1.0, 1.0)]))
        speed = np.degrees(Rotation.from_matrix(np.swapaxes(R[:-1], 1, 2) @ R[1:]).magnitude()) * fps
        bad = np.zeros(len(R), bool)
        bad[:-1] |= speed > limit
        bad[1:] |= speed > limit
        if not bad.any():
            break
        w = maximum_filter1d(bad.astype(float), 2 * max(1, round(2.5 * sigma * fps)) + 1, mode="nearest")
        soft = gaussian_filter1d(q * flip[:, None], max(sigma * fps, 0.7), axis=0, mode="nearest")
        R = blend(R, Rotation.from_quat(soft).as_matrix(), gaussian_filter1d(w, 0.03 * fps, mode="nearest"))
    return R


def finger_dir(d, m, knuckle):
    """Keep a finger bone direction (in its parent's rest axes) within what a finger can do."""
    flex = np.degrees(np.arctan2(-d[:, 1], d[:, 0] * m))
    side = np.degrees(np.arcsin(np.clip(d[:, 2], -1, 1)))
    flex = np.where(flex < -100, 180.0, flex)  # beyond a fist, not bent over backwards
    flex = np.radians(np.clip(flex, *((-30, 95) if knuckle else (-10, 110))))
    side = np.radians(np.clip(side, -25, 25) if knuckle else np.clip(side, -8, 8))
    return np.stack([m * np.cos(flex) * np.cos(side), -np.sin(flex) * np.cos(side), np.sin(side)], -1)


def cone(d, axis, most):
    """Limit the angle between unit directions d and an axis to `most` degrees."""
    ang = np.arccos(np.clip((d * axis).sum(-1), -1, 1))
    side = _unit(d - axis * (d * axis).sum(-1, keepdims=True))
    a = np.minimum(ang, np.radians(most))[:, None]
    return np.where((ang > np.radians(most))[:, None], axis * np.cos(a) + side * np.sin(a), d)


def limb(parent, a, a0, s0, mid, seen, w, fps):
    """Global rotation of an upper arm or thigh. The twist follows the bend axis `seen` of the elbow or knee where the
    joint is bent (weight w), relative to the shortest swing out of a natural pose `mid`, so that a straight limb neither
    flips nor spins."""
    mid = _unit(np.asarray(mid, float))
    ap = _mul(np.swapaxes(parent, -1, -2), a)
    R = parent @ swing(mid, ap) @ swing(a0, mid)
    s = _mul(R, s0)
    cs = np.stack([(seen * s).sum(-1), (seen * np.cross(a, s)).sum(-1)], -1)
    return turn(R, a, smooth_angle(cs, w, fps))


def _bend_axis(u, v):
    """Hinge axis of a joint between unit directions u and v, and how much it can be trusted."""
    n = np.cross(u, v)
    ang = np.degrees(np.arctan2(np.linalg.norm(n, axis=-1), (u * v).sum(-1)))
    return _unit(n), smoothstep(ang, 8, 30) * (1 - smoothstep(ang, 165, 178))


def solve(P, C, fps, fingers=True):
    """P (T,75,3) in Unreal space, C (T,75). Returns (joints, root positions (T,3), global rotations (T,n,3,3))."""
    P, C = to_bvh(P), np.asarray(C, float)
    T = len(P)
    joints, rots, index, pos = [], [], {}, {}

    def add(name, parent, offset, R, end=None):
        offset = np.asarray(offset, float)
        pi = index[parent] if parent else -1
        pos[name] = root if pi < 0 else pos[parent] + _mul(rots[pi], offset)
        index[name] = len(joints)
        joints.append(Joint(name, pi, offset, None if end is None else np.asarray(end, float)))
        rots.append(R)

    def at(name):
        return P[:, J[name]]
    root = (at("left_hip") + at("right_hip")) / 2
    chest_top = (at("left_shoulder") + at("right_shoulder")) / 2
    ears = (at("left_ear") + at("right_ear")) / 2
    torso, across = _len(chest_top - root), at("left_hip") - at("right_hip")
    shoulders = at("left_shoulder") - at("right_shoulder")

    # torso
    hips = frame(across, chest_top - root, X, Y)
    up = _unit(chest_top - root - _mul(hips, Y * 0.2 * torso))
    spine_x = [_basis(up, v)[..., 1] for v in (across, shoulders)]
    chest = frame(up, shoulders, Y, X)
    add("Hips", None, (0, 0, 0), hips)
    add("Spine", "Hips", Y * 0.2 * torso, frame(up, spine_x[0] + spine_x[1], Y, X))
    add("Chest", "Spine", Y * 0.3 * torso, chest)
    head = frame(at("left_ear") - at("right_ear"), at("nose") - ears, X, Z * np.cos(NOSE_DROP) - Y * np.sin(NOSE_DROP))
    head = calm(head, fps)
    neck = _len(ears - chest_top)
    skull = ears - _mul(head, Y * 0.35 * neck)
    pos_neck = pos["Chest"] + _mul(chest, Y * 0.5 * torso)
    half = blend(chest, head, 0.5)
    along = _unit(skull - pos_neck)
    add("Neck", "Chest", Y * 0.5 * torso, half @ swing(Y, _mul(np.swapaxes(half, -1, -2), along)))
    add("Head", "Neck", Y * _len(skull - pos_neck), head, end=Y * (0.35 * neck + 12))

    seen = {s: C[:, [h, h + 9]].min(1) > 0.2 for s, h in (("left", LH), ("right", RH))}
    use_fingers = fingers and max(v.sum() for v in seen.values()) >= 5
    shape = {}
    for side, h in (("left", LH), ("right", RH)):
        if use_fingers and seen[side].sum() >= 5:
            shape[side] = _hand_shape(P[seen[side], h:h + 21], 1 if side == "left" else -1)
    for side, h, m in (("left", LH, 1), ("right", RH, -1)):
        _arm(add, pos, at, P[:, h:h + 21], seen[side], side, m, chest, 0.5 * torso, fps,
             shape.get(side, next(iter(shape.values()), None)))
    for side, m in (("left", 1), ("right", -1)):
        _leg(add, pos, at, side, m, hips, _len(across), fps)
    return joints, root, np.stack(rots, 1)


def _hand_frame(H, m):
    return frame(H[:, 9] - H[:, 0], H[:, 17] - H[:, 5], X * m, -Z)


def _hand_shape(H, m):
    """Knuckle positions in the hand (mirrored to a left hand) and finger bone lengths, constant over the take."""
    local = np.median(np.einsum("tji,tnj->tni", _hand_frame(H, m), H - H[:, :1]), axis=0) * (m, 1, 1)
    return {i: local[i] for _, (i, *_) in FINGERS} | {
        (a, b): _len(H[:, b] - H[:, a]) for _, f in FINGERS for a, b in zip(f, f[1:])}


def _arm(add, pos, at, H, seen, side, m, chest, chest_up, fps, shape):
    S, out = side.capitalize(), X * m
    sh, el, wr = at(side + "_shoulder"), at(side + "_elbow"), at(side + "_wrist")
    start = np.array([2.5 * m, chest_up, 0])
    d = sh - pos["Chest"] - _mul(chest, start)
    clav = chest @ swing(out, _mul(np.swapaxes(chest, -1, -2), _unit(d)))
    add(S + "Shoulder", "Chest", start, clav)
    joint = pos[S + "Shoulder"] + _mul(clav, out * _len(d))
    upper, lower = _unit(el - joint), _unit(wr - el)
    hinge, w = _bend_axis(upper, lower)
    R_up = limb(chest, upper, out, -Y * m, (0.5 * m, -0.6, 0.6), hinge, w, fps)
    add(S + "Arm", S + "Shoulder", out * _len(d), R_up)
    elbow = joint + _mul(R_up, out * _len(el - sh))
    lower = _unit(wr - elbow)
    R_low = frame(lower, _mul(R_up, -Y * m), out, -Y * m)

    # hand: tracked hand, otherwise a careful guess from the two knuckles of the body landmarks
    ix, pk = at(side + "_index"), at(side + "_pinky")
    hand = blend(R_low, frame((ix + pk) / 2 - wr, pk - ix, out, -Z), 0.5)
    trust = gaussian_filter1d(seen.astype(float), 0.08 * fps, mode="nearest")
    if seen.any():
        # hold the last tracked pose through a gap while the weight fades
        i = np.arange(len(seen))
        near = np.flatnonzero(seen)
        k = np.clip(np.searchsorted(near, i), 1, max(len(near) - 1, 1)) if len(near) > 1 else np.zeros(len(i), int)
        if len(near) > 1:
            k = np.where(np.abs(near[k - 1] - i) <= np.abs(near[k] - i), k - 1, k)
        H = (H - H[:, :1])[near[k]]
        hand = blend(hand, _hand_frame(H, m), trust)
    hand = calm(hand, fps)
    # share the roll of the wrist with the forearm
    sec, ref = _mul(hand, -Z), _mul(R_low, -Z)
    sec = sec - lower * (sec * lower).sum(-1, keepdims=True)
    cs = np.stack([(sec * ref).sum(-1), (sec * np.cross(lower, ref)).sum(-1)], -1)
    roll = smooth_angle(_unit(cs, (1.0, 0.0)), np.linalg.norm(cs, axis=-1), fps)
    # beyond 100 degrees the share fades out, so that +180 and -180 give the same forearm
    R_low = turn(R_low, lower, 0.5 * roll * (1 - smoothstep(np.abs(roll), 1.75, np.pi)))
    add(S + "ForeArm", S + "Arm", out * _len(el - sh), R_low)
    add(S + "Hand", S + "ForeArm", out * _len(wr - el), hand, end=None if shape else out * 0.35 * _len(wr - el))
    if not shape:
        return
    for finger, ids in FINGERS:
        thumb = finger == "Thumb"
        rest = _unit(np.array([0.6 * m, -0.2, 0.75])) if thumb else out
        parent, R, offset = S + "Hand", hand, shape[ids[0]] * (m, 1, 1)
        for n, (a, b) in enumerate(zip(ids, ids[1:]), 1):
            curl = np.radians(8 if thumb else 14)  # relaxed hand while the fingers are not visible
            relaxed = _mul(R, rest * np.cos(curl) - Y * np.sin(curl))
            goal = relaxed
            if seen.any():
                goal = _unit(H[:, b] - H[:, a]) * trust[:, None] + relaxed * (1 - trust)[:, None]
            d = _mul(np.swapaxes(R, -1, -2), _unit(goal))
            d = cone(d, rest, 60) if thumb else finger_dir(d, m, n == 1)
            R = R @ calm(swing(rest, d), fps)
            length = rest * max(shape[(a, b)], 0.3)
            name = f"{S}Hand{finger}{n}"
            add(name, parent, offset, R, end=length if n == 3 else None)
            parent, offset = name, length


def _leg(add, pos, at, side, m, hips, width, fps):
    S = side.capitalize()
    hip, kn, an, he, toe = (at(f"{side}_{n}") for n in ("hip", "knee", "ankle", "heel", "foot_index"))
    offset = X * m * width / 2
    joint = pos["Hips"] + _mul(hips, offset)
    upper, lower = _unit(kn - joint), _unit(an - kn)
    hinge, w = _bend_axis(upper, lower)
    sole = _unit(toe - he)
    side_of_foot = np.cross(-lower, sole)  # points to the left for a foot that points forward
    w = w * ((hinge * _mul(hips, X)).sum(-1) > -0.3)  # a knee never bends forward: that is noise on a straight leg
    foot_w = 0.15 * smoothstep(np.linalg.norm(side_of_foot, axis=-1), 0.3, 0.8)
    seen = hinge * w[:, None] + _unit(side_of_foot) * foot_w[:, None]
    R_up = limb(hips, upper, -Y, X, (0, -0.8, 0.6), _unit(seen), np.linalg.norm(seen, axis=-1), fps)
    add(S + "UpLeg", "Hips", offset, R_up)
    knee = joint + _mul(R_up, -Y * _len(kn - hip))
    lower = _unit(an - knee)
    R_low = frame(lower, _mul(R_up, X), -Y, X)
    add(S + "Leg", S + "UpLeg", -Y * _len(kn - hip), R_low)

    # an ankle bends the toes up to 35 degrees above and 60 below the neutral position
    down = _unit(lower)
    a = np.degrees(np.arccos(np.clip((sole * down).sum(-1), -1, 1)))
    flat = _unit(sole - down * (sole * down).sum(-1, keepdims=True))
    b = np.radians(np.clip(a, 30, 125))[:, None]
    sole_ok = np.where(((a < 30) | (a > 125))[:, None], down * np.cos(b) + flat * np.sin(b), sole)

    # foot: heel to toe is forward; the ankle above that line gives the tilt, unless it is too close to it
    above = an - he - sole * ((an - he) * sole).sum(-1, keepdims=True)
    t = smoothstep(np.linalg.norm(above, axis=-1), 1.5, 3.5)[:, None]
    up = _unit(above) * t + -lower * (1 - t)
    inv = np.swapaxes(frame(sole, up, Z, Y), -1, -2)
    foot = calm(frame(sole_ok, up, Z, Y), fps)
    ball, tip = (np.median(_mul(inv, he + (toe - he) * k - an), axis=0) for k in (0.7, 1.0))
    add(S + "Foot", S + "Leg", -Y * _len(an - kn), foot)
    add(S + "ToeBase", S + "Foot", ball, foot, end=tip - ball)


def euler_zxy(R):
    """Degrees (T,3) as Zrotation Xrotation Yrotation, continuous over time."""
    e = np.empty((len(R), 3))
    s = np.clip(R[:, 2, 1], -1, 1)
    e[:, 1] = np.arcsin(s)
    e[:, 0] = np.arctan2(-R[:, 0, 1], R[:, 1, 1])
    e[:, 2] = np.arctan2(-R[:, 2, 0], R[:, 2, 2])
    lock = np.abs(s) > 1 - 1e-9
    if lock.any():
        e[lock, 0], e[lock, 2] = np.arctan2(R[lock, 1, 0], R[lock, 0, 0]), 0
    e = np.degrees(e)
    for t in range(1, len(e)):
        best = None
        for c in (e[t], np.array([e[t, 0] + 180, 180 - e[t, 1], e[t, 2] + 180])):
            c = c - 360 * np.round((c - e[t - 1]) / 360)
            cost = np.abs(c - e[t - 1]).sum()
            if best is None or cost < best[0] - 1e-9:
                best = cost, c
        e[t] = best[1]
    return e


def fk(joints, root, R):
    """Joint positions {name: (T,3)} and end sites {name + "_end"} from global rotations."""
    out = {}
    for i, j in enumerate(joints):
        out[j.name] = root if j.parent < 0 else out[joints[j.parent].name] + _mul(R[:, j.parent], j.offset)
        if j.end is not None:
            out[j.name + "_end"] = out[j.name] + _mul(R[:, i], j.end)
    return out


def write_bvh(path, joints, root, R, fps):
    kids = {i: [k for k, j in enumerate(joints) if j.parent == i] for i in range(-1, len(joints))}
    lines, order = ["HIERARCHY"], []

    def off(v):
        return "OFFSET " + " ".join(f"{x + 0.0:.5f}" for x in np.round(v, 5))

    def emit(i, tab):
        j = joints[i]
        order.append(i)
        lines.append(f"{tab}{'ROOT' if j.parent < 0 else 'JOINT'} {j.name}")
        lines.append(tab + "{")
        lines.append(f"{tab}\t{off(j.offset)}")
        rot = "Zrotation Xrotation Yrotation"
        lines.append(f"{tab}\tCHANNELS " + (f"6 Xposition Yposition Zposition {rot}" if j.parent < 0 else f"3 {rot}"))
        for k in kids[i]:
            emit(k, tab + "\t")
        if j.end is not None:
            lines.extend([f"{tab}\tEnd Site", tab + "\t{", f"{tab}\t\t{off(j.end)}", tab + "\t}"])
        lines.append(tab + "}")
    emit(0, "")
    cols = [root]
    for i in order:
        p = joints[i].parent
        cols.append(euler_zxy(R[:, i] if p < 0 else np.swapaxes(R[:, p], -1, -2) @ R[:, i]))
    data = np.concatenate(cols, 1)
    lines += ["MOTION", f"Frames: {len(data)}", f"Frame Time: {1 / fps:.8f}"]
    lines += [" ".join(f"{v + 0.0:.4f}" for v in row) for row in np.round(data, 4)]
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def read_bvh(path):
    """Minimal independent reader, used to check what was written. Returns (joints, root, global rotations, fps)."""
    with open(path, encoding="ascii") as f:
        tok = f.read().split()
    joints, stack, chans, i, end = [], [], [], 1, False
    while tok[i] != "MOTION":
        t = tok[i]
        if t in ("ROOT", "JOINT"):
            joints.append([tok[i + 1], stack[-1] if stack else -1, None, None])
            i += 2
        elif t == "End":
            end = True
            i += 2
        elif t == "{":
            stack.append(-2 if end else len(joints) - 1)
            i += 1
        elif t == "}":
            end = False
            stack.pop()
            i += 1
        elif t == "OFFSET":
            v = np.array(tok[i + 1:i + 4], float)
            joints[stack[-2] if end else stack[-1]][3 if end else 2] = v
            i += 4
        elif t == "CHANNELS":
            n = int(tok[i + 1])
            chans += [(stack[-1], c) for c in tok[i + 2:i + 2 + n]]
            i += 2 + n
        else:
            raise ValueError(f"Unexpected {t!r} in BVH")
    n, dt = int(tok[i + 2]), float(tok[i + 5])
    data = np.array(tok[i + 6:], float).reshape(n, len(chans))
    R = np.broadcast_to(np.eye(3), (n, len(joints), 3, 3)).copy()
    root = np.zeros((n, 3))
    for k, (j, c) in enumerate(chans):
        if c.endswith("position"):
            root[:, "XYZ".index(c[0])] = data[:, k]
        else:
            R[:, j] = R[:, j] @ Rotation.from_euler(c[0].lower(), data[:, k:k + 1], degrees=True).as_matrix()
    for j, (_, p, *_) in enumerate(joints):
        if p >= 0:
            R[:, j] = R[:, p] @ R[:, j]
    return [Joint(*j) for j in joints], root, R, 1 / dt


# BVH joint -> landmark, for the error check
CHECK = {f"{s.capitalize()}{b}": f"{s}_{n}" for s in ("left", "right") for b, n in (
    ("Arm", "shoulder"), ("ForeArm", "elbow"), ("Hand", "wrist"), ("UpLeg", "hip"), ("Leg", "knee"),
    ("Foot", "ankle"), ("ToeBase_end", "foot_index"))}


def errors(P, C, positions):
    """Distance in cm between the skeleton and the take, {joint: (T,)}; fingers only where they were tracked."""
    P = to_bvh(P)
    out = {b: np.linalg.norm(positions[b] - P[:, J[n]], axis=-1) for b, n in CHECK.items()}
    for S, h in (("Left", LH), ("Right", RH)):
        ok = np.asarray(C)[:, [h, h + 9]].min(1) > 0.2
        for finger, ids in FINGERS:
            for n, k in enumerate(ids[:3], 1):
                name = f"{S}Hand{finger}{n}"
                if name in positions and ok.any():
                    out[name] = np.linalg.norm(positions[name] - P[:, h + k], axis=-1)[ok]
    return out
