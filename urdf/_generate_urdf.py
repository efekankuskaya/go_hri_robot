"""Generates go_hri_robot/urdf/avatar.urdf (simple geometric avatar).

Frames: x = forward (toward the RViz camera), y = robot's left, z = up.
Arm, hand and finger links extend along their local -z axis.
Usage: python3 gen_urdf.py THUMB_JSON OUT
"""
import json
import math
import os
import sys

import yaml

thumb = json.load(open(sys.argv[1])) if len(sys.argv) > 2 else {
    "base": [0.036, 0.006, -0.030], "rpy": [0.0, -0.55, 0.0], "axis": [0.8, 0.0, 0.6]}
out = sys.argv[-1]
S = 1.35   # uniform hand scale (bigger hand = OK sign easier to read)

COLORS = {
    "body": "0.93 0.94 0.96 1",
    "accent": "0.98 0.62 0.25 1",
    "joint": "0.55 0.60 0.68 1",
    "face": "0.16 0.20 0.27 1",
    "eye": "1 1 1 1",
    "pupil": "0.08 0.09 0.12 1",
    "hand": "0.85 0.87 0.91 1",
}

L = []
w = L.append


def fmt(v):
    return " ".join(f"{x:.4f}".rstrip("0").rstrip(".") if x != 0 else "0" for x in v)


_mat_count = [0]


def visual(geom, xyz=(0, 0, 0), rpy=(0, 0, 0), color="body", part=None):
    """One visual. With `part`, link() puts it in its own fixed child link named `part`."""
    _mat_count[0] += 1
    xml = (f'    <visual>\n      <origin xyz="{fmt(xyz)}" rpy="{fmt(rpy)}"/>\n'
           f'      <geometry>{geom}</geometry>\n'
           f'      <material name="{color}_{_mat_count[0]:02d}"><color rgba="{COLORS[color]}"/></material>\n'
           f'    </visual>\n')
    return xml, color, part, geom, xyz, rpy


def box(x, y, z):
    return f'<box size="{fmt((x, y, z))}"/>'


def cyl(r, l):
    return f'<cylinder radius="{r}" length="{l}"/>'


def sph(r):
    return f'<sphere radius="{r}"/>'


REC = None   # list while recording the right arm (for the mirrored left arm), else None


def link(name, *visuals):
    """Every link must be single-coloured: RViz 2 (Jazzy) shows all visuals of a link in the
    colour of the first one. Visuals with a `part` name go into a child link `part`, attached
    with a fixed joint `part`_fixed at the parent origin (the visual keeps its own origin)."""
    own = [v for v in visuals if v[2] is None]
    parts = [v for v in visuals if v[2] is not None]
    colors = {v[1] for v in own}
    assert len(colors) <= 1, f"link {name} has several colours {colors}: give the extra visuals a part name"
    global REC
    rec, REC = REC, None
    if rec is not None:
        rec.append(("link", name, visuals))
    w(f'  <link name="{name}">\n' + "".join(v[0] for v in own) + '  </link>\n')
    for xml, _, part, *_ in parts:
        w(f'  <link name="{part}">\n{xml}  </link>\n')
        joint(f"{part}_fixed", name, part, jtype="fixed")
    REC = rec


def joint(name, parent, child, xyz=(0, 0, 0), rpy=(0, 0, 0), axis=None, lim=None, mimic=None, jtype="revolute"):
    if REC is not None:
        REC.append(("joint", name, parent, child, xyz, rpy, axis, mimic, jtype))
    s = f'  <joint name="{name}" type="{jtype}">\n    <parent link="{parent}"/>\n    <child link="{child}"/>\n'
    s += f'    <origin xyz="{fmt(xyz)}" rpy="{fmt(rpy)}"/>\n'
    if axis:
        s += f'    <axis xyz="{fmt(axis)}"/>\n'
    if lim:
        s += f'    <limit lower="{lim[0]}" upper="{lim[1]}" effort="10" velocity="10"/>\n'
    if mimic:
        s += f'    <mimic joint="{mimic}" multiplier="1.0" offset="0"/>\n'
    w(s + '  </joint>\n')


w('<?xml version="1.0"?>\n<!-- Go HRI avatar: simple geometric robot (head, neck, right arm, hand).\n'
  '     Generated; all shapes are URDF primitives, no external assets (no licence needed).\n'
  '     x = forward (toward the camera), y = robot left, z = up. -->\n<robot name="go_hri_avatar">\n')

# --- torso ---
link("base_link",
     visual(box(0.24, 0.36, 0.38), (0, 0, 0.19)),
     visual(cyl(0.045, 0.016), (0.126, 0, 0.27), (0, 1.5708, 0), "accent", "chest_badge"),
     visual(cyl(0.05, 0.04), (0, -0.19, 0.36), (1.5708, 0, 0), "joint", "r_shoulder_cap"),
     visual(cyl(0.05, 0.04), (0, 0.19, 0.36), (1.5708, 0, 0), "joint", "l_shoulder_cap"))

# --- neck / head ---
joint("neck_yaw", "base_link", "neck_link", (0, 0, 0.38), axis=(0, 0, 1), lim=(-1.0, 1.0))
link("neck_link", visual(cyl(0.035, 0.06), (0, 0, 0.03), color="joint"))
joint("neck_pitch", "neck_link", "neck_pitch_link", (0, 0, 0.06), axis=(0, 1, 0), lim=(-0.6, 0.6))
link("neck_pitch_link")
joint("head_roll", "neck_pitch_link", "head_link", axis=(1, 0, 0), lim=(-0.5, 0.5))
link("head_link",
     visual(box(0.22, 0.28, 0.22), (0, 0, 0.12)),
     visual(box(0.006, 0.24, 0.17), (0.111, 0, 0.12), color="face", part="face_screen"),
     visual(box(0.004, 0.07, 0.012), (0.115, 0, 0.065), color="accent", part="mouth"),
     visual(cyl(0.045, 0.03), (0, 0.15, 0.12), (1.5708, 0, 0), "accent", "l_ear"),
     visual(cyl(0.045, 0.03), (0, -0.15, 0.12), (1.5708, 0, 0), "accent", "r_ear"),
     visual(cyl(0.008, 0.06), (0, 0, 0.26), color="joint", part="antenna"),
     visual(sph(0.02), (0, 0, 0.30), color="accent", part="antenna_ball"))
for side, y in (("r", -0.058), ("l", 0.058)):
    joint("eyes_yaw" if side == "r" else "l_eye_yaw", "head_link", f"{side}_eye",
          (0.10, y, 0.14), axis=(0, 0, 1), lim=(-0.6, 0.6), mimic=None if side == "r" else "eyes_yaw")
    link(f"{side}_eye", visual(sph(0.036), color="eye"), visual(sph(0.015), (0.026, 0, 0), color="pupil", part=f"{side}_pupil"))

# --- right arm (recorded, then mirrored into the static left arm) ---
REC = []
joint("r_shoulder_pitch", "base_link", "r_shoulder_link", (0, -0.235, 0.36), axis=(0, 1, 0), lim=(-3.1, 1.0))
link("r_shoulder_link", visual(sph(0.045), color="joint"))
joint("r_shoulder_roll", "r_shoulder_link", "r_upper_arm", axis=(1, 0, 0), lim=(-1.5, 0.3))
link("r_upper_arm", visual(cyl(0.035, 0.20), (0, 0, -0.10)))
joint("r_elbow", "r_upper_arm", "r_forearm", (0, 0, -0.20), axis=(0, 1, 0), lim=(-2.7, 0.0))
link("r_forearm", visual(sph(0.038), color="joint"), visual(cyl(0.032, 0.17), (0, 0, -0.095), part="r_forearm_shell"))
joint("r_wrist_roll", "r_forearm", "r_wrist_link", (0, 0, -0.18), axis=(0, 0, 1), lim=(-3.2, 3.2))
link("r_wrist_link", visual(sph(0.026), color="joint"))
joint("r_wrist_pitch", "r_wrist_link", "r_hand", axis=(1, 0, 0), lim=(-1.0, 1.0))
# palm: width along x, thickness along y (palm faces +y = toward the body), length along -z
link("r_hand", visual(box(0.078 * S, 0.026 * S, 0.08 * S), (0, 0, -0.048 * S), color="hand"))

FINGERS = [("index", 0.028, "r_index"), ("middle", 0.0095, "r_fingers"),
           ("ring", -0.0095, "r_fingers"), ("pinky", -0.028, "r_fingers")]
LEN = {"index": (0.036, 0.030), "middle": (0.040, 0.032), "ring": (0.037, 0.030), "pinky": (0.030, 0.025)}
for name, x, driver in FINGERS:
    l1, l2 = (v * S for v in LEN[name])
    prox, dist = f"r_{name}_prox", f"r_{name}_dist"
    jn = driver if (name == "index" or name == "middle") else f"r_{name}"
    joint(jn, "r_hand", prox, (x * S, 0, -0.088 * S), axis=(1, 0, 0), lim=(-0.2, 1.8),
          mimic=None if jn == driver else driver)
    link(prox, visual(box(0.016 * S, 0.018 * S, l1), (0, 0, -l1 / 2), color="hand"))
    joint(f"r_{name}_distal", prox, dist, (0, 0, -l1), axis=(1, 0, 0), lim=(-0.2, 1.8), mimic=driver)
    link(dist, visual(box(0.015 * S, 0.016 * S, l2), (0, 0, -l2 / 2), color="hand"),
         visual(sph(0.008 * S), (0, 0, -l2), color="hand"))

# thumb: frame orientation and swing axis chosen so the tip meets the curled index tip (OK sign)
joint("r_thumb", "r_hand", "r_thumb_prox", tuple(v * S for v in thumb["base"]), tuple(thumb["rpy"]),
      axis=tuple(thumb["axis"]), lim=(-0.3, 1.8))
link("r_thumb_prox", visual(box(0.018 * S, 0.018 * S, 0.034 * S), (0, 0, -0.017 * S), color="hand"))
joint("r_thumb_distal", "r_thumb_prox", "r_thumb_dist", (0, 0, -0.034 * S), axis=tuple(thumb["axis"]),
      lim=(-0.3, 1.8), mimic="r_thumb")
link("r_thumb_dist", visual(box(0.016 * S, 0.016 * S, 0.028 * S), (0, 0, -0.014 * S), color="hand"),
     visual(sph(0.008 * S), (0, 0, -0.028 * S), color="hand"))

RIGHT_ARM, REC = REC, None

# --- left arm: static mirror image (y -> -y) of the right arm in its neutral pose ---
# Every joint of the right arm becomes a fixed joint frozen at its neutral angle (mimic joints at
# their driver's angle), and every frame is reflected through the x-z plane: T -> M T M with
# M = diag(1, -1, 1). Boxes, cylinders and spheres are symmetric under that reflection.
NEUTRAL_YAML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "gestures.yaml")
neutral = {j: math.radians(float(v)) for j, v in yaml.safe_load(open(NEUTRAL_YAML))["neutral"].items()}


def mat_rpy(r, p, y):
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return [[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
            [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
            [-sp, cp * sr, cp * cr]]


def mat_axis(a, t):
    n = math.sqrt(sum(v * v for v in a))
    x, y, z = (v / n for v in a)
    c, s_, C = math.cos(t), math.sin(t), 1 - math.cos(t)
    return [[c + x * x * C, x * y * C - z * s_, x * z * C + y * s_],
            [y * x * C + z * s_, c + y * y * C, y * z * C - x * s_],
            [z * x * C - y * s_, z * y * C + x * s_, c + z * z * C]]


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def rpy_of(R):
    p = math.asin(max(-1.0, min(1.0, -R[2][0])))
    return (math.atan2(R[2][1], R[2][2]), p, math.atan2(R[1][0], R[0][0]))


def mirror(xyz, R):
    """Reflect a transform through the x-z plane: M T M with M = diag(1, -1, 1)."""
    sg = (1, -1, 1)
    return ((xyz[0], -xyz[1], xyz[2]),
            rpy_of([[R[i][j] * sg[i] * sg[j] for j in range(3)] for i in range(3)]))


def lname(n):
    assert n.startswith("r_"), n
    return "l_" + n[2:]


def clean(v):
    return tuple(0.0 if abs(x) < 1e-9 else round(x, 5) for x in v)


for item in RIGHT_ARM:
    if item[0] == "joint":
        _, name, parent, child, xyz, rpy, axis, mimic, jtype = item
        R = mat_rpy(*rpy)
        if jtype != "fixed":
            R = matmul(R, mat_axis(axis, neutral[mimic or name]))
        mxyz, mrpy = mirror(xyz, R)
        joint(f"{lname(name)}_fixed", "base_link" if parent == "base_link" else lname(parent),
              lname(child), clean(mxyz), clean(mrpy), jtype="fixed")
    else:
        _, name, visuals = item
        mv = []
        for _, color, part, geom, xyz, rpy in visuals:
            mxyz, mrpy = mirror(xyz, mat_rpy(*rpy))
            mv.append(visual(geom, clean(mxyz), clean(mrpy), color, part and lname(part)))
        link(lname(name), *mv)

w('</robot>\n')
open(out, "w").write("".join(L))
print("wrote", out)
