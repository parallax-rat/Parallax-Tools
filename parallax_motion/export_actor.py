# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

"""Export a Parallax skin and publish a portable Node3D scene, without editing the source."""
import json
import runpy
import time
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

import bpy

if not bpy.app.background:
    raise RuntimeError("Run from Parallax Motion")
project, rig_name, key, model_path, scene_path, strict, *extra = sys.argv[sys.argv.index("--") + 1:]
project = Path(project).resolve()
if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", key):
    raise ValueError("Use a character name beginning with a letter")
model, scene = Path(model_path), Path(scene_path)
if not (project / "project.godot").is_file():
    raise ValueError("Select a Godot project root")
for path in (model, scene):
    if not path.resolve().is_relative_to(project):
        raise ValueError("Destination outside project")
model_uri = "res://" + model.relative_to(project).as_posix()
update = bool(extra and extra[-1] == "--update")
if update:
    extra.pop()
settings = json.loads(extra[0]) if extra else None
preview = Path(extra[1]) if len(extra) > 1 else None
def check_scene():
    if scene.exists() and f'path="{model_uri}"' not in scene.read_text(encoding="utf8"):
        raise ValueError(f"{scene.name} uses a different model. Choose another Actor name")


if update:
    check_scene()
if not preview and not update and any(p.exists() for p in (model, scene, Path(str(model)+".import"))):
    raise FileExistsError(f"{key} already exists. Choose a new actor name")
ctx = bpy.context
rig = ctx.scene.objects.get(rig_name)
if not rig or rig.type != "ARMATURE":
    raise ValueError(f"Missing {rig_name}. Choose the generated rigged .blend")
if strict == "1":
    clean = lambda name: re.sub(r"^mixamorig[:_]", "", name)
    names = [clean(b.name) for b in rig.data.bones]
    if len(set(names)) != 65 or len(names) != 65 or "Hips" not in names:
        raise ValueError("Select a generated Parallax export rig or disable the skeleton check")
    parents = [names.index(clean(b.parent.name)) if b.parent else -1 for b in rig.data.bones]
meshes = [o for o in ctx.scene.objects if o.type == "MESH" and o.find_armature() == rig]
if not meshes:
    raise ValueError("No meshes skinned to the export armature")
if ctx.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.select_all(action="DESELECT")
rig.data.pose_position = "REST"
for ob in [rig, *meshes]:
    ob.hide_viewport = False
    ob.hide_select = False
    ob.hide_set(False)
    ob.select_set(True)
ctx.view_layer.objects.active = rig
ctx.view_layer.update()
label = key.replace("-", " ").replace("_", " ").title()
text = f"""[gd_scene format=3]

[ext_resource type="PackedScene" path="{model_uri}" id="skin"]

[node name="{label.replace(" ", "")}" type="Node3D"]

[node name="Model" parent="." instance=ExtResource("skin")]
"""


def publish(path, data, replace=False):
    # Never expose a partially written resource to the editor's file scanner.
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as tmp:
        tmp.write(data)
    try:
        if replace:
            os.replace(tmp.name, path)
        elif os.name == "nt":
            os.rename(tmp.name, path)  # Windows refuses an existing destination.
        else:
            os.link(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


if settings:
    finish = runpy.run_path(str(Path(__file__).with_name("texture_finish.py")))["finish"]
    height = max((o.matrix_world @ v.co).z for o in meshes for v in o.data.vertices)
    finish(meshes, key, height, settings, preview)
if preview:
    print("Saved comparison", preview)
else:
    with tempfile.TemporaryDirectory(prefix="parallax_actor_") as folder:
        glb = Path(folder) / model.name
        result = bpy.ops.export_scene.gltf(
            filepath=str(glb), export_format="GLB", use_selection=True,
            export_animations=False, export_skins=True, export_yup=True,
            export_cameras=False, export_lights=False, export_materials="EXPORT",
            export_rest_position_armature=True,
        )
        if "FINISHED" not in result:
            raise RuntimeError("GLB export failed")
        data = glb.read_bytes()
        size = struct.unpack_from("<I", data, 12)[0]
        doc = json.loads(data[20:20+size])
        nodes = doc["nodes"]
        if not doc.get("skins") or doc.get("animations"):
            raise ValueError("Expected a skinned model without embedded animations")
        for skin in doc["skins"] if strict == "1" else []:
            ids = {re.sub(r"^mixamorig[:_]", "", nodes[j]["name"]): j for j in skin["joints"]}
            if set(ids) != set(names) or len(skin["joints"]) != 65:
                raise ValueError("Unexpected skeleton. Select the generated export armature")
            for bone, parent in zip(names, parents):
                if parent >= 0 and ids[bone] not in nodes[ids[names[parent]]].get("children", []):
                    raise ValueError(f"Unexpected parent for {bone}")
            # Normalize only the exported copy so Godot can resolve Skeleton3D:Hips etc.
            for bone, index in ids.items():
                nodes[index]["name"] = bone
        if strict == "1":
            chunk = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf8")
            chunk += b" " * (-len(chunk) % 4)
            binary = data[20 + size:]
            data = data[:8] + struct.pack("<II", 20 + len(chunk) + len(binary), len(chunk)) + b"JSON" + chunk + binary
        if sum("mesh" in n and "skin" in n for n in nodes) != len(meshes):
            raise ValueError("A selected character part lost its skin")
        if update:
            check_scene()
        for path in (model, scene):
            path.parent.mkdir(parents=True, exist_ok=True)
        previous = model.read_bytes() if update and model.exists() else None
        if previous is not None:
            folder = project / ".parallax_backups"
            if not folder.resolve().is_relative_to(project):
                raise ValueError("Backup folder outside project")
            folder.mkdir(parents=True, exist_ok=True)
            publish(folder / f"{key}_{time.time_ns()}.glb.bak", previous)
        publish(model, data, replace=previous is not None)
        try:
            if not update or not scene.exists():
                publish(scene, text.encode("utf8"))
            else:
                check_scene()
        except Exception:
            if model.read_bytes() == data:
                if previous is None:
                    model.unlink()
                else:
                    publish(model, previous, replace=True)
            raise
    print(f"Exported {len(meshes)} meshes. Published {scene}")
