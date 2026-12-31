# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

"""Publish selected rigid meshes from a temporary Blender snapshot as one GLB."""

import json
import os
from pathlib import Path
import runpy
import struct
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector


if not bpy.app.background:
    raise RuntimeError("Run from Parallax Texture Finishing")
snapshot, destination, key, origin, mode, settings = sys.argv[sys.argv.index("--") + 1:]
snapshot, destination = Path(snapshot), Path(destination)
settings = json.loads(settings)
meta = json.loads(snapshot.with_suffix(".json").read_text(encoding="utf8"))
if mode not in ("preview", "export") or origin not in ("WORLD", "GROUND"):
    raise ValueError("Unexpected export mode or origin")
if mode == "export" and (destination.suffix.lower() != ".glb" or destination.exists() or Path(str(destination) + ".import").exists()):
    raise FileExistsError("Choose a new GLB name; existing models are protected")

for obj in list(bpy.context.scene.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
with bpy.data.libraries.load(str(snapshot), link=False) as (src, dst):
    dst.objects = [name for name in meta if name in src.objects]
meshes = []
for obj in dst.objects:
    if not obj or obj.type != "MESH":
        continue
    bpy.context.collection.objects.link(obj)
    obj.parent = None
    obj.matrix_world = Matrix(meta[obj.name])
    obj.hide_viewport = False
    obj.hide_select = False
    obj.hide_set(False)
    obj.select_set(True)
    meshes.append(obj)
if not meshes or len(meshes) != len(meta):
    raise ValueError("The selection snapshot lost mesh objects")
bpy.context.view_layer.objects.active = meshes[0]
bpy.context.view_layer.update()
if origin == "GROUND":
    corners = [obj.matrix_world @ Vector(corner) for obj in meshes for corner in obj.bound_box]
    lo = Vector([min(p[i] for p in corners) for i in range(3)])
    hi = Vector([max(p[i] for p in corners) for i in range(3)])
    shift = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    for obj in meshes:
        obj.matrix_world = Matrix.Translation(-shift) @ obj.matrix_world
    bpy.context.view_layer.update()
if settings:
    finish = runpy.run_path(str(Path(__file__).with_name("static_texture_finish.py")))["finish_static"]
    finish(meshes, key, settings, destination if mode == "preview" else None)
if mode == "preview":
    if not settings or not destination.is_file():
        raise ValueError("Enable texture finishing for a comparison")
else:
    with tempfile.TemporaryDirectory(prefix="parallax_static_") as folder:
        glb = Path(folder) / destination.name
        result = bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", use_selection=True,
            export_animations=False, export_skins=False, export_yup=True, export_cameras=False,
            export_lights=False, export_materials="EXPORT")
        if "FINISHED" not in result:
            raise RuntimeError("GLB export failed")
        data = glb.read_bytes()
        if data[:4] != b"glTF":
            raise ValueError("Invalid GLB")
        length = struct.unpack_from("<I", data, 12)[0]
        doc = json.loads(data[20:20 + length])
        if not doc.get("meshes") or doc.get("skins") or doc.get("animations"):
            raise ValueError("Expected a rigid mesh GLB without skins or animation")
        if sum("mesh" in node for node in doc["nodes"]) != len(meshes):
            raise ValueError("A selected mesh was lost during export")
        if destination.exists() or Path(str(destination) + ".import").exists():
            raise FileExistsError("Destination already exists")
        # Publish atomically so the Godot file scanner never sees a partial GLB.
        with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False) as tmp:
            tmp.write(data)
        try:
            if os.name == "nt":
                os.rename(tmp.name, destination)
            else:
                os.link(tmp.name, destination)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    print(f"Published {len(meshes)} static mesh(es): {destination}", flush=True)
