# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

"""Sample the evaluated Blender rig or import a humanoid motion into a fresh background session."""
import argparse
import json
import math
from pathlib import Path
import re
import sys

import bpy
from mathutils import Quaternion, Vector, Matrix


parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--rig", default="Character_Export", help="Name of the skinned export armature")
parser.add_argument("--source", type=Path, help="Mixamo FBX, BVH or animated GLB")
parser.add_argument("--action", help="Select an imported Blender action")
parser.add_argument("--map", type=Path, help="JSON object mapping game bone names to capture bone names")
parser.add_argument("--neutral-frame", type=int, help="Use this Blender frame in a T-pose as the calibration pose")
parser.add_argument("--loop", action="store_true")
parser.add_argument("--arm-clearance", type=float, default=0.0, help="Extra outward swing in degrees for relaxed arms")
parser.add_argument("--no-arm-alignment", action="store_true", help="Keep source rest offsets unchanged")
parser.add_argument("--travel", action="store_true", help="Include horizontal travel instead of keeping motion in place")
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
if not bpy.app.background or args.output.suffix != ".tres" or args.output.exists():
    raise ValueError("Run in background mode and choose a new .tres filename")

scene = bpy.context.scene
start, end = scene.frame_start, scene.frame_end
target = scene.objects.get(args.rig)
if not target or target.type != "ARMATURE":
    raise ValueError("Choose the target export armature in the saved rig")
if args.source:
    before = set(scene.objects)
    ext = args.source.suffix.lower()
    path = str(args.source.resolve())
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path, use_anim=True)
    elif ext == ".bvh":
        bpy.ops.import_anim.bvh(filepath=path, update_scene_fps=True, update_scene_duration=True)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    else:
        raise ValueError("Expected FBX, BVH or glTF skeletal animation")
    rigs = [o for o in scene.objects if o not in before and o.type == "ARMATURE"]
    if len(rigs) != 1:
        raise ValueError("Supply one animated armature")
    rig = rigs[0]
    anim = rig.animation_data_create()
    if args.action:
        anim.use_nla = False
        anim.action = bpy.data.actions[args.action]
        if anim.action.slots:
            anim.action_slot = anim.action.slots[0]
    if not anim.action:
        raise ValueError("Select an action via --action")
    start, end = map(round, anim.action.frame_range)
else:
    rig = scene.objects.get(args.rig)
    if not rig or rig.type != "ARMATURE":
        raise ValueError(f"Missing export armature {args.rig}. Select a rigged .blend file.")
    rig.hide_set(False)

# Read local bind transforms directly from the saved export rig.
axis = Matrix.Rotation(-math.pi / 2, 4, "X")
joints = list(target.data.bones)
bones = [re.sub(r"^mixamorig[:_]", "", b.name) for b in joints]
if len(set(bones)) != 65 or len(bones) != 65 or bones[0] != "Hips" or "Spine2" not in bones:
    raise ValueError("Choose the generated 65-bone target rig")
parents = [joints.index(b.parent) if b.parent else -1 for b in joints]
matrices = [axis @ target.matrix_world @ b.matrix_local for b in joints]
rest = [mat.to_quaternion().normalized() for mat in matrices]
offsets = [(matrices[parent].inverted() @ mat if parent >= 0 else mat).translation.copy()
           for parent,mat in zip(parents,matrices)]
hip = offsets[0]
aliases = json.loads(args.map.read_text()) if args.map else {}
def clean(name):
    return re.sub(r"^mixamorig\d*[_:]?", "", name.split(":")[-1], flags=re.I).lower()

lookup = {clean(b.name): b.name for b in rig.data.bones}
names = [aliases.get(key, lookup.get(key.lower())) for key in bones]
required = ["Hips", "Head", "Spine"] + [s + k for s in ("Left", "Right") for k in ("Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot")]
missing = [key for key in required if names[bones.index(key)] not in rig.data.bones]
if missing or end <= start:
    raise ValueError(f"Check frame range and --map. Missing bones {missing}")
print("Mapped", sum(bool(n) for n in names), "bones. Unmapped", [k for k,n in zip(bones,names) if not n])
fps = scene.render.fps / scene.render.fps_base
scene.frame_set(start)
axis = Matrix.Rotation(-math.pi / 2, 4, "X")
world = axis @ rig.matrix_world
bind = [(world @ rig.data.bones[n].matrix_local).to_quaternion().inverted() if n else None for n in names]
origin = world @ rig.data.bones[names[0]].head_local
feet = [world @ rig.data.bones[names[bones.index(s + "Foot")]].head_local for s in ("Left", "Right")]
height = origin.y - sum(p.y for p in feet) / 2
if height < 0.0001:
    raise ValueError("Check capture up axis and neutral pose")
if args.neutral_frame is not None:
    if not start <= args.neutral_frame <= end:
        raise ValueError(f"Neutral frame must be in {start}..{end}")
    scene.frame_set(args.neutral_frame)
    neutral = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    world = axis @ neutral.matrix_world
    bind = [(world @ neutral.pose.bones[n].matrix).to_quaternion().inverted() if n else None for n in names]
    origin = world @ neutral.pose.bones[names[0]].head
# Calibrate upper arm and forearm separately. Preserve axial twist and
# keep each wrist's world rotation independent of elbow rest differences.
arms = []
for side, sign in (("Left", 1), ("Right", -1)):
    arm, elbow, hand = [bones.index(side + part) for part in ("Arm", "ForeArm", "Hand")]
    arms.append((arm, elbow, hand, sign))
    if not args.source or args.no_arm_alignment:
        continue
    def neutral_point(index):
        if args.neutral_frame is not None:
            return world @ neutral.pose.bones[names[index]].head
        return world @ rig.data.bones[names[index]].head_local
    for joint, child in ((arm, elbow), (elbow, hand)):
        target = (rest[joint] @ offsets[child]).normalized()
        source = (neutral_point(child) - neutral_point(joint)).normalized()
        if source.length < 0.9:
            raise ValueError(f"Degenerate arm segment at {bones[joint]}")
        bind[joint] = bind[joint] @ target.rotation_difference(source)


def smooth(low, high, x):
    t = min(1.0, max(0.0, (x - low) / (high - low)))
    return t * t * (3 - 2 * t)


def clear_arms(rotations):
    # The adjustment fades to zero for raised, bent or crossing arms.
    chest = bones.index("Spine2")
    body = rotations[chest] @ rest[chest].inverted()
    for arm, elbow, hand, sign in arms:
        upper = body.inverted() @ (rotations[arm] @ offsets[elbow]).normalized()
        lower = body.inverted() @ (rotations[elbow] @ offsets[hand]).normalized()
        weight = smooth(.72, .94, -upper.y) * smooth(.60, .92, -lower.y)
        weight *= smooth(-.30, -.04, sign * (upper.x + lower.x) * .5)
        turn = Quaternion(body @ Vector((0, 0, 1)), math.radians(sign * args.arm_clearance * weight))
        for j in range(arm, len(bones)):
            if j in (arm, elbow) or bones[j].startswith(bones[hand]):
                rotations[j] = turn @ rotations[j]


scale = (hip.y - sum(matrices[bones.index(s+"Foot")].translation.y for s in ("Left", "Right")) / 2) / height
tracks = [[] for _ in bones]
positions = []
for frame in range(start, end + 1):
    scene.frame_set(frame)
    pose = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    world = axis @ pose.matrix_world
    globals_ = []
    for i, name in enumerate(names):
        parent = parents[i]
        if name:
            rot = (world @ pose.pose.bones[name].matrix).to_quaternion() @ bind[i] @ rest[i]
        else:
            rot = globals_[parent] @ rest[parent].inverted() @ rest[i]
        globals_.append(rot)
    if args.arm_clearance:
        clear_arms(globals_)
    for i, rot in enumerate(globals_):
        parent = parents[i]
        local = (globals_[parent].inverted() @ rot if parent >= 0 else rot).normalized()
        if tracks[i] and tracks[i][-1].dot(local) < 0:
            local.negate()
        tracks[i].append(local)
    displacement = (world @ pose.pose.bones[names[0]].head - origin) * scale
    if not args.travel:
        displacement.x = displacement.z = 0
    positions.append(hip + displacement)

lines = ['[gd_resource type="Animation" format=3]', '', '[resource]',
         f'length = {(end-start)/fps:.9g}', f'step = {1/fps:.9g}', f'loop_mode = {int(args.loop)}']
def add(index, kind, bone, values):
    data = []
    for frame, value in enumerate(values):
        components = (value.x, value.y, value.z, value.w) if kind == "rotation_3d" else tuple(value)
        data.extend([frame / fps, 1, *components])
    if not all(map(math.isfinite, data)):
        raise ValueError(f"Invalid pose at {bone}")
    keys = ", ".join(f"{v:.8g}" for v in data)
    for prop, val in (("type", f'"{kind}"'), ("path", f'NodePath("Skeleton3D:{bone}")'),
                      ("interp", "1"), ("keys", f"PackedFloat32Array({keys})")):
        lines.append(f"tracks/{index}/{prop} = {val}")
for i, name in enumerate(bones):
    add(i, "rotation_3d", name, tracks[i])
add(len(bones), "position_3d", "Hips", positions)
with args.output.open("x", encoding="utf8", newline="\n") as output:
    output.write("\n".join(lines) + "\n")
print("Exported", args.output, end-start+1, "frames at", fps, "fps")

