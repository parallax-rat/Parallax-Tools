# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

"""Finish rigid mesh textures without the humanoid assumptions of texture_finish."""

from pathlib import Path
import runpy

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

helpers = runpy.run_path(str(Path(__file__).with_name("texture_finish.py")))
geometry, raster, occlusion, image_from_array = (helpers[k] for k in (
    "geometry", "raster", "occlusion", "image_from_array"))
palette = helpers["palette"]


def image_pixels(image, width, height):
    temp = image.copy()
    try:
        temp.scale(width, height)
        data = np.empty(width * height * 4, np.float32)
        temp.pixels.foreach_get(data)
        return data.reshape(height, width, 4)
    finally:
        bpy.data.images.remove(temp)


def image_source(material):
    bs = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if material and material.node_tree else None
    if not bs:
        return None, None
    links = bs.inputs["Base Color"].links
    tex = links[0].from_node if links else None
    return bs, tex if tex and tex.type == "TEX_IMAGE" and tex.image else None


def bake_occlusion(uv, triangles, ao, size):
    """Return no bake when UV interiors overlap; repeated shadows would be wrong."""
    values = np.zeros((size, size))
    used = np.zeros((size, size), bool)
    interior = used.copy()
    for tri, vi in zip(uv * size, triangles):
        for y, x, weights in raster([tri], size):
            inside = weights.min(axis=1) > .025
            if np.any(interior[y[inside], x[inside]]):
                return None
            interior[y[inside], x[inside]] = True
            values[y, x] = weights @ ao[vi]
            used[y, x] = True
    for _ in range(3):
        for axis, step in [(0, 1), (0, -1), (1, 1), (1, -1)]:
            fill = (~used) & np.roll(used, step, axis)
            # Do not wrap lighting across opposite texture edges.
            if axis == 0:
                fill[0 if step == 1 else -1, :] = False
            else:
                fill[:, 0 if step == 1 else -1] = False
            values[fill] = np.roll(values, step, axis)[fill]
            used |= fill
    return values


def comparison(records, output):
    """Fit the entire selection into a fixed three-quarter orthographic view."""
    n = 460
    eye = np.array([1., -2., 1.2])
    eye /= np.linalg.norm(eye)
    right = np.cross([0., 0., 1.], eye)
    right /= np.linalg.norm(right)
    up = np.cross(eye, right)
    axes = np.stack([right, up], axis=1)
    projected = np.concatenate([record[0].reshape(-1, 3) @ axes for record in records])
    lo, hi = projected.min(0), projected.max(0)
    scale = n * .88 / max((hi - lo).max(), 1e-6)
    centre = (lo + hi) / 2
    canvas = np.full((n, n * 2, 3), [.075, .086, .107])
    depth = np.full((n, n), -np.inf)
    for points, uv, before, after, colour in records:
        screen = (points @ axes - centre) * scale + n / 2
        for j, xy in enumerate(screen):
            normal = np.cross(points[j, 1] - points[j, 0], points[j, 2] - points[j, 0])
            normal /= max(np.linalg.norm(normal), 1e-8)
            # Identical neutral display light on both sides, not baked into the texture.
            shade = .72 + .28 * abs(normal @ eye)
            for y, x, weights in raster([xy], n):
                d = weights @ (points[j] @ eye)
                front = d > depth[y, x]
                y, x, d = y[front], x[front], d[front]
                depth[y, x] = d
                for shift, image in ((0, before), (n, after)):
                    if image is None:
                        canvas[y, x + shift] = np.asarray(colour) * shade
                    else:
                        u, v = np.mod(weights[front] @ uv[j], 1).T
                        canvas[y, x + shift] = image[(v * image.shape[0]).astype(int), (u * image.shape[1]).astype(int), :3] * shade
    pic = image_from_array("Original left - finished right", canvas)
    pic.filepath_raw = str(output)
    pic.file_format = "PNG"
    pic.save()


def finish_static(meshes, key, settings, preview=None):
    data = [geometry(ob) for ob in meshes]
    xyz, polys = [], []
    for points, _, faces in data:
        polys.extend((faces + len(xyz)).tolist())
        xyz.extend(points.tolist())
    if not polys:
        raise ValueError("No mesh triangles to finish")
    tree = BVHTree.FromPolygons(xyz, polys, all_triangles=True) if settings["ao"] else None
    # Local creases, not whole-building shadows; use metres from the actual mesh.
    extent = np.ptp(np.asarray(xyz), axis=0).max()
    radius = float(np.clip(extent * .048, .005, .25))
    records, count, skipped = [], 0, 0
    for ob, (points, normals, faces) in zip(meshes, data):
        mesh = ob.data
        uv = np.array([l.uv[:] for l in mesh.uv_layers.active.data]) if mesh.uv_layers.active else None
        loops = np.array([t.loops[:] for t in mesh.loop_triangles])
        ids = np.array([t.material_index for t in mesh.loop_triangles])
        ao = occlusion(tree, points, normals, radius) if tree else None
        for index in np.unique(ids):
            slot = ob.material_slots[index] if index < len(ob.material_slots) else None
            material = slot.material if slot else None
            bs, tex = image_source(material)
            mask = ids == index
            tr = faces[mask]
            pts = points[tr]
            coords = uv[loops[mask]] if uv is not None else np.zeros((len(tr), 3, 2))
            linear = np.clip(np.asarray(bs.inputs["Base Color"].default_value[:3]) if bs else np.full(3, .5), 0, 1)
            colour = np.where(linear <= .0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - .055)
            before = after = None
            if tex and uv is not None and tex.image.source in ("FILE", "GENERATED") and min(tex.image.size) > 0:
                img = tex.image
                w, h = img.size
                du, dv = coords[:, 1] - coords[:, 0], coords[:, 2] - coords[:, 0]
                uv_area = np.abs(du[:, 0] * dv[:, 1] - du[:, 1] * dv[:, 0]).sum()
                surface = np.linalg.norm(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]), axis=1).sum()
                # Estimate the physical side length of the source image from UV area.
                metres = np.sqrt(surface / max(uv_area, 1e-8))
                side = int(np.clip(round(metres * 1000 / settings["pixel"] / 8) * 8, 32, max(32, min(1024, max(w, h)))))
                # Quantizer works on a square; restore the original image aspect ratio afterwards.
                rgba = image_pixels(img, side, side)
                rgb = rgba[:, :, :3].astype(float)
                if preview:
                    before = image_pixels(img, max(1, min(w, 1024)), max(1, min(h, 1024)))
                tiled = coords.min() < -.001 or coords.max() > 1.001 or tex.inputs["Vector"].is_linked
                occ = bake_occlusion(coords, tr, ao, side) if ao is not None and not tiled and uv_area > 1e-8 else None
                if occ is not None:
                    rgb = np.clip(rgb * (1 - np.clip(occ * settings["ao"] * settings["strength"] * 1.12, 0, .57))[:, :, None], 0, 1)
                elif ao is not None:
                    print("Texture-only (tiled, mapped or overlapping UVs):", material.name, flush=True)
                opts = dict(palette["LIGHT"], colours=settings["colors"], pixel_mm=settings["pixel"],
                            dither=settings["dither"] * settings["strength"], grit=.02 * settings["strength"])
                out = palette["roughen"](rgb, side * settings["pixel"] / 1000, opts, False)
                out = np.clip(rgb + (out - rgb) * min(settings["strength"], 1), 0, 1)
                ow, oh = max(1, round(side * w / max(w, h))), max(1, round(side * h / max(w, h)))
                ys = np.minimum((np.arange(oh) * side / oh).astype(int), side - 1)
                xs = np.minimum((np.arange(ow) * side / ow).astype(int), side - 1)
                after = out[ys[:, None], xs]
                alpha = rgba[ys[:, None], xs, 3] if bs.inputs["Alpha"].is_linked or material.surface_render_method == "BLENDED" else None
                tag = f"{key}_{count:02d}"
                pic = image_from_array(tag, after, alpha)
                copy = material.copy()
                copy.name = tag
                node = copy.node_tree.nodes.get(tex.name)
                node.image = pic
                node.interpolation = "Closest"
                slot.link = "OBJECT"
                slot.material = copy
                count += 1
                print("Finished", ob.name, material.name, f"{ow}x{oh}", flush=True)
            else:
                skipped += 1
                print("Unchanged material (no supported image/UV):", material.name if material else ob.name, flush=True)
            if preview:
                records.append((pts, coords, before, after, colour))
    if not count:
        print("No supported image textures; preserving original materials", flush=True)
    if preview:
        comparison(records, preview)
    print(f"Finished {count} material(s); {skipped} unchanged", flush=True)
