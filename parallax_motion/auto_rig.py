# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

"""Build a character in an isolated Blender process from a selection snapshot."""

import sys, runpy, math, json, shutil
from pathlib import Path
import bpy, addon_utils
import numpy as np
from mathutils import Matrix, Vector, Quaternion

if not bpy.app.background:
    raise RuntimeError("Run from the Parallax sidebar")
snapshot, dest, name, height, angle = sys.argv[sys.argv.index("--") + 1 :]
height = float(height)
dest = Path(dest)
if dest.exists():
    raise FileExistsError(dest)
C = bpy.context
ops = bpy.ops
ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("rigify", default_set=True)
templates = [
    Path(x) / "metarigs/Godot Rigs/human_5_fingers.py"
    for d in bpy.utils.script_paths()
    for k in ["rigify", "addons"]
    for x in (Path(d) / k).glob("Rigodotify*")
]
template = next((p for p in templates if p.is_file()), None)
if not template:
    raise ValueError("Install the Rigodotify five-finger Rigify feature set")
info = json.loads(Path(snapshot).with_suffix(".json").read_text())
with bpy.data.libraries.load(snapshot, link=False) as (src, dst):
    dst.objects = list(info)
parts = dst.objects
for o in parts:
    C.scene.collection.objects.link(o)
    o.parent = None
    o.data = o.data.copy()
    o.animation_data_clear()
    o.constraints.clear()
    o.matrix_world = Matrix.Identity(4)
    o.data.transform(
        Matrix.Rotation(math.radians(float(angle)), 4, "Z") @ Matrix(info[o.name])
    )
    o.vertex_groups.clear()
C.view_layer.update()


def coords(ob):
    a = np.empty(len(ob.data.vertices) * 3)
    ob.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


def put(ob, a):
    ob.data.vertices.foreach_set("co", a.ravel())
    ob.data.update()


def only(ob):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


points = np.vstack([coords(o) for o in parts])
lo, hi = points.min(axis=0), points.max(axis=0)
span = hi - lo
if span[2] < 1e-5 or not 0.72 < span[0] / span[2] < 1.34 or span[1] > 0.5 * span[2]:
    raise ValueError(
        "Select one complete upright T-pose and check the facing direction"
    )
base = (hi + lo) * 0.5
base[2] = lo[2]
scale = height / span[2]
for o in parts:
    o.data.transform(Matrix.Scale(scale, 4) @ Matrix.Translation(-Vector(base)))
    if o.data.shape_keys:
        raise ValueError("Use plain meshes without shape keys")
def landmarks(a, over={}):
    h = a[:, 2].max()
    ax = np.abs(a[:, 0])
    L = {"top": h, "tip": float(ax.max())}
    centre = a[(ax < 0.018 * h) & (a[:, 2] > 0.3 * h) & (a[:, 2] < 0.62 * h)]
    L["crotch"] = float(centre[:, 2].min()) if len(centre) else 0.46 * h
    zs = np.arange(0.74, 0.92, 0.005) * h
    w = [ax[np.abs(a[:, 2] - z) < 0.008 * h].max(initial=0) or 9 for z in zs]
    L["neck"] = float(zs[int(np.argmin(w))])
    low = a[(np.abs(a[:, 2] - 0.66 * h) < 0.015 * h)]
    if not len(low) or np.abs(low[:, 0]).max() > 0.21 * h:
        raise ValueError("Check for a horizontal T-pose with the arms out to the sides")
    L["shoulder"] = float(np.abs(low[:, 0]).max())
    L["wrist"] = L["shoulder"] + 0.72 * (L["tip"] - L["shoulder"])
    leg = a[np.abs(a[:, 2] - 0.5 * L["crotch"]) < 0.03 * h]
    L["leg"] = float((np.abs(leg[:, 0]).max() + np.abs(leg[:, 0]).min()) / 2)
    L.update(over)
    xs = np.linspace(L["shoulder"], L["tip"] * 0.97, 12)
    line = []
    for x in xs:
        sl = a[np.abs(ax - x) < 0.02 * h]
        line.append(
            (
                (sl[:, 1].min() + sl[:, 1].max()) / 2,
                (sl[:, 2].min() + sl[:, 2].max()) / 2,
            )
        )
    L["arm"] = (xs, np.array(line))
    ys = []
    zz = np.array([0.1, 0.25, 0.4, 0.55, 0.65, 0.72]) * h
    for z in zz:
        sl = a[(np.abs(a[:, 2] - z) < 0.02 * h) & (ax < L["shoulder"] * 1.1)]
        ys.append((sl[:, 1].min() + sl[:, 1].max()) / 2)
    hd = a[a[:, 2] > L["neck"] + 0.03 * h]
    L["spine"] = (
        np.append(zz, L["neck"] + 0.05 * h),
        np.append(ys, (hd[:, 1].min() + hd[:, 1].max()) / 2),
    )
    return L


def surface(ob, a):
    """Points spread over the faces, because low-poly models have long gaps between corners."""
    ob.data.calc_loop_triangles()
    t = np.array([x.vertices for x in ob.data.loop_triangles])
    n = max(1, min(6, int((200000 / max(1, len(t))) ** 0.5)))
    g = [(i / n, j / n) for i in range(n + 1) for j in range(n + 1 - i)]
    return np.vstack(
        [a[t[:, 0]] * u + a[t[:, 1]] * v + a[t[:, 2]] * (1 - u - v) for u, v in g]
    )


B = landmarks(np.vstack([surface(o, coords(o)) for o in parts]))


def select(o, mode="OBJECT"):
    if C.object and C.object.mode != "OBJECT":
        ops.object.mode_set(mode="OBJECT")
    ops.object.select_all(action="DESELECT")
    o.select_set(True)
    C.view_layer.objects.active = o
    if mode != "OBJECT":
        ops.object.mode_set(mode=mode)


def meta():
    ops.object.armature_add()
    m = C.object
    m.name = name + "_metarig"
    select(m, "EDIT")
    m.data.edit_bones.remove(m.data.edit_bones[0])
    runpy.run_path(str(template))["create"](m)
    select(m)
    return m


name_base = name
m = meta()

mapping = dict(
    zip(
        ["spine"] + ["spine.%03d" % i for i in range(1, 6)],
        ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"],
    )
)
for side, prefix in [(".L", "Left"), (".R", "Right")]:
    for src, dst in zip(
        "shoulder upper_arm forearm hand thigh shin foot toe".split(),
        "Shoulder Arm ForeArm Hand UpLeg Leg Foot ToeBase".split(),
    ):
        mapping[src + side] = prefix + dst
    for finger in ["Index", "Middle", "Ring", "Pinky", "Thumb"]:
        for j in range(1, 4):
            mapping[
                ("thumb" if finger == "Thumb" else "f_" + finger.lower())
                + ".%02d" % j
                + side
            ] = prefix + "Hand" + finger + str(j)


# Fit the installed five-finger metarig to the selected mesh in metres.
select(m, "EDIT")
eb = m.data.edit_bones
base = {b.name: (b.head.copy(), b.tail.copy()) for b in eb}
wrist = base["hand.L"][0].x
shoulder = base["upper_arm.L"][0].x
tip = max(pair[1].x for pair in base.values())
hip_z = base["thigh.L"][0].z
neck_z = base["spine.004"][0].z
top = base["spine.005"][1].z
leg_x = base["thigh.L"][0].x
body_width = B["shoulder"] * .88
pelvis = min(B["crotch"] + .044 * height, .57 * height)
def fit(v):
    x, y, z = v
    ax = abs(x)
    if ax >= shoulder - .0001 and z > hip_z:
        xx = np.interp(ax, [shoulder, wrist, tip], [body_width, B["wrist"], B["tip"]])
        xs, centres = B["arm"]
        yy, zz = [np.interp(xx, xs, centres[:, k]) for k in (0, 1)]
        centre = base["upper_arm.L"][0]
        return Vector((math.copysign(xx, x), yy + (y-centre.y)*height/top,
                       zz + (z-centre.z)*height/top))
    zz = np.interp(z, [0, hip_z, neck_z, top], [0, pelvis, B["neck"], height])
    width = B["leg"]/leg_x if z <= hip_z else body_width/shoulder
    return Vector((x*width, np.interp(zz, *B["spine"]) + y*height/top, zz))

for b in eb:
    h,t = base[b.name]
    b.head, b.tail = fit(h), fit(t)
for side in (".L", ".R"):
    eb["shoulder"+side].tail = eb["upper_arm"+side].head
    # A slight bend keeps the IK pole stable on a perfectly straight T-pose.
    elbow = eb["forearm"+side]
    elbow.head.y += .008*height
    eb["upper_arm"+side].tail = elbow.head
select(m)
ops.pose.rigify_generate()
rig = m.data.rigify_target_rig
select(rig)
# Export a compact, parent-ordered rig from the generated deform bones.
parents = {"Hips": None}
def chain(parent, sequence):
    for item in sequence:
        parents[item] = parent
        parent = item

chain("Hips", ["Spine", "Spine1", "Spine2", "Neck", "Head", "HeadTop_End"])
for prefix in ("Left", "Right"):
    chain("Hips", [prefix+k for k in ("UpLeg", "Leg", "Foot", "ToeBase", "Toe_End")])
    chain("Spine2", [prefix+k for k in ("Shoulder", "Arm", "ForeArm", "Hand")])
    for finger in ("Index", "Middle", "Ring", "Pinky", "Thumb"):
        chain(prefix+"Hand", [prefix+"Hand"+finger+str(i) for i in range(1,5)])
inverse = {dst: src for src,dst in mapping.items()}
game = bpy.data.objects.new(name_base + "_Export", bpy.data.armatures.new(name_base + "_Skeleton"))
C.scene.collection.objects.link(game)
select(game, "EDIT")
for key,parent in parents.items():
    b = game.data.edit_bones.new(key)
    if parent:
        b.parent = game.data.edit_bones[parent]
    if key in inverse:
        deform = rig.data.bones["DEF-"+inverse[key]]
        b.head = deform.head_local
        b.tail = deform.tail_local
        b.matrix = deform.matrix_local
    else:
        b.head = b.parent.tail
        b.tail = b.head + (b.parent.tail-b.parent.head).normalized() * height * .008
        b.use_deform = False
select(game)
# Blender heat weighting is calculated on the user's geometry.
fallback_count = 0
for ob in parts:
    select(game)
    ob.select_set(True)
    ops.object.parent_set(type="ARMATURE_AUTO")
    groups = {g.index for g in ob.vertex_groups if g.name in inverse}
    missing = [v.index for v in ob.data.vertices if not any(g.group in groups and g.weight > 0 for g in v.groups)]
    if missing:
        # Non-manifold accessories may defeat the heat solver. Blend nearest bone segments.
        a = coords(ob)[missing]
        distances = []
        for key in inverse:
            bone = game.data.bones[key]
            delta = a - np.array(bone.head_local)
            axis = np.array(bone.tail_local - bone.head_local)
            t = np.clip((delta @ axis)/max(axis @ axis, 1e-12), 0, 1)
            distances.append(np.sum((delta - t[:, None]*axis)**2, axis=1))
        d = np.stack(distances, axis=1)
        near = np.argpartition(d, 3, axis=1)[:, :4]
        weights = (np.take_along_axis(d, near, axis=1) + (.012*height)**2)**-3
        weights /= weights.sum(axis=1, keepdims=True)
        vg = [ob.vertex_groups.get(k) or ob.vertex_groups.new(name=k) for k in inverse]
        for index, row, values in zip(missing, near, weights):
            for j, weight in zip(row, values):
                vg[j].add([index], float(weight), "REPLACE")
        fallback_count += len(missing)
    # Keep four normalized influences per vertex for a stable GLB export.
    groups = {g.index: g for g in ob.vertex_groups if g.name in inverse}
    for v in ob.data.vertices:
        weights = sorted(((g.weight, g.group) for g in v.groups if g.group in groups), reverse=True)
        total = sum(w for w, _ in weights[:4])
        if total < 1e-10:
            raise ValueError(f"Unweighted vertex {v.index} in {ob.name}")
        for w, index in weights[4:]:
            groups[index].remove([v.index])
        for w, index in weights[:4]:
            groups[index].add([v.index], w / total, "REPLACE")
    if not ob.find_armature():
        raise ValueError("Could not bind " + ob.name)
select(rig)
rig.name = name_base + "_Controls"
select(rig, "EDIT")
drivers = rig.data.collections.new("Export links")
for src, dst in mapping.items():
    parent = rig.data.edit_bones.get("DEF-" + src)
    if not parent:
        raise ValueError("Missing Rigify bone " + src)
    b = rig.data.edit_bones.new("LINK-" + dst)
    b.parent = parent
    b.use_deform = False
    origin = game.data.bones[dst]
    b.head = origin.head_local
    b.tail = origin.tail_local
    b.matrix = rig.matrix_world.inverted() @ game.matrix_world @ origin.matrix_local
    drivers.assign(b)
select(rig)
drivers.is_visible = False
game["Rigify"] = 1.0
game.id_properties_ui("Rigify").update(
    min=0.0,
    max=1.0,
    description="1 uses the control rig. Set to 0 to preview actions on the export rig.",
)
for dst in mapping.values():
    b = game.pose.bones[dst]
    for mode in (
        ["COPY_LOCATION", "COPY_ROTATION"] if dst == "Hips" else ["COPY_ROTATION"]
    ):
        c = b.constraints.new(mode)
        c.target = rig
        c.subtarget = "LINK-" + dst
        c.name = "Rigify control"
        d = c.driver_add("influence").driver
        d.type = "AVERAGE"
        v = d.variables.new()
        v.name = "use_rigify"
        v.targets[0].id = game
        v.targets[0].data_path = '["Rigify"]'
C.view_layer.update()
C.view_layer.update()
err = max((b.head - b.bone.head_local).length for b in game.pose.bones)
if err > 0.015 * height:
    raise ValueError(f"Rig alignment error {err:.3f} m. Check the T-pose")
C.scene.render.fps = 30
for ob in (m, game):
    ob.hide_set(True)
rig.show_in_front = True
select(rig, "POSE")
for area in C.screen.areas:
    if area.type == "VIEW_3D":
        v = area.spaces.active
        v.region_3d.view_location = (0, 0, height * 0.53)
        v.region_3d.view_distance = height * 1.9
        v.region_3d.view_rotation = Quaternion((1, 0, 0), math.pi / 4)
        v.region_3d.view_perspective = "ORTHO"
        v.shading.type = "SOLID"
        v.shading.color_type = "TEXTURE"
        v.overlay.show_floor = False
bpy.data.orphans_purge(do_recursive=True)
ops.file.pack_all()
temp = Path(snapshot).with_name("generated.blend")
if "FINISHED" not in ops.wm.save_as_mainfile(filepath=str(temp), compress=True):
    raise RuntimeError("Failed to save rig")
with temp.open("rb") as source, dest.open("xb") as out:
    shutil.copyfileobj(source, out)
if fallback_count:
    print(f"Review weights: {fallback_count} vertices used nearest-bone fallback")
print(f"Mapped 65 bones on {len(parts)} meshes. Rest error {err:.5f}")
