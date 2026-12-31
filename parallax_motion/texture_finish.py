# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

"""Bake a soft overhead key and local occlusion into the game's unlit albedo."""

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils import Vector
from pathlib import Path
import runpy

palette = runpy.run_path(str(Path(__file__).with_name("retro_palette.py")))


def raster(tris, n):
    # Pixel-centre barycentrics for UV baking and the front-view comparison.
    for tri in tris:
        a, b, c = tri
        u, v = b - a, c - a
        det = u[0] * v[1] - u[1] * v[0]
        if abs(det) < 1e-7:
            continue
        x, y = np.maximum(0, np.floor(tri.min(0)).astype(int))
        X, Y = np.minimum(n, np.ceil(tri.max(0)).astype(int))
        if x >= X or y >= Y:
            continue
        yy, xx = np.mgrid[y:Y, x:X]
        dx, dy = xx + 0.5 - a[0], yy + 0.5 - a[1]
        j = (dx * v[1] - dy * v[0]) / det
        k = (dy * u[0] - dx * u[1]) / det
        keep = (j >= 0) & (k >= 0) & (j + k <= 1)
        yield yy[keep], xx[keep], np.stack([1 - j - k, j, k], -1)[keep]


def geometry(ob):
    me = ob.data
    me.calc_loop_triangles()
    xyz = np.array([ob.matrix_world @ v.co for v in me.vertices])
    normal = ob.matrix_world.to_3x3().inverted().transposed()
    normals = np.array([(normal @ v.normal).normalized() for v in me.vertices])
    faces = np.array([t.vertices[:] for t in me.loop_triangles])
    return xyz, normals, faces


def occlusion(tree, xyz, normals, radius):
    # Fixed Fibonacci directions keep re-exports reproducible.
    z = (np.arange(64) + 0.5) / 32 - 1
    theta = np.arange(64) * 2.39996323
    r = np.sqrt(1 - z * z)
    rays = np.column_stack([r * np.cos(theta), r * np.sin(theta), z])
    directions = [Vector(d) for d in rays]
    hits = []
    for p, n in zip(xyz, normals):
        origin = Vector(p + n * 0.001)
        weights = np.maximum(rays @ n, 0)
        total = 0
        for i in np.flatnonzero(weights > 0.04):
            distance = tree.ray_cast(origin, directions[i], radius)[3]
            if distance is not None:
                total += weights[i] * (1 - distance / radius)
        hits.append(total / max(weights.sum(), 1))
    return np.array(hits)


def image_from_array(name, rgb, alpha=None):
    h, w = rgb.shape[:2]
    image = bpy.data.images.new(name, width=w, height=h, alpha=alpha is not None)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[:, :, :3] = rgb
    if alpha is not None:
        rgba[:, :, 3] = alpha
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()
    return image


def finish(meshes, key, height, settings, preview=None):
    data = [geometry(o) for o in meshes]
    xyz = []
    polys = []
    for points, _, tri in data:
        polys.extend((tri + len(xyz)).tolist())
        xyz.extend(points.tolist())
    tree = BVHTree.FromPolygons(xyz, polys, all_triangles=True)
    strength = settings["strength"]
    N = 460
    if preview:
        canvas = np.full((N, 2 * N, 3), [0.075, 0.086, 0.107])
        depth = np.full((N, N), np.inf)
    processed = 0
    for ob, (points, normals, faces) in zip(meshes, data):
        me = ob.data
        if not me.uv_layers.active:
            continue
        uv = np.array([l.uv[:] for l in me.uv_layers.active.data])
        loops = np.array([t.loops[:] for t in me.loop_triangles])
        ids = np.array([t.material_index for t in me.loop_triangles])
        ao = (
            occlusion(tree, points, normals, 0.048 * height)
            if settings["ao"]
            else np.zeros(len(points))
        )
        for slot in ob.material_slots:
            mat = slot.material
            if not mat or not mat.node_tree:
                continue
            bs = next(
                (
                    node
                    for node in mat.node_tree.nodes
                    if node.type == "BSDF_PRINCIPLED"
                ),
                None,
            )
            if not bs or not bs.inputs["Base Color"].links:
                continue
            tex = bs.inputs["Base Color"].links[0].from_node
            if tex.type != "TEX_IMAGE" or not tex.image:
                continue
            img = tex.image
            mask = ids == slot.slot_index
            tr = faces[mask]
            if not len(tr):
                continue
            coords = uv[loops[mask]]
            if coords.min() < -0.001 or coords.max() > 1.001:
                print("Skipped tiled material", mat.name)
                continue
            pts = points[tr]
            du = coords[:, 1] - coords[:, 0]
            dv = coords[:, 2] - coords[:, 0]
            area_uv = np.abs(du[:, 0] * dv[:, 1] - du[:, 1] * dv[:, 0]).sum()
            if area_uv < 1e-7:
                continue
            area = np.linalg.norm(
                np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]), axis=1
            ).sum()
            metres = np.sqrt(area / area_uv)
            face = pts[:, :, 2].min() > height * 0.68 or "head" in ob.name.lower()
            size = settings["pixel"] * (0.8 if face else 1)
            w, h = img.size
            if min(w, h) < 1:
                raise ValueError("Missing image " + img.name)
            n = int(
                np.clip(round(metres * 1000 / size / 8) * 8, 32, min(1024, max(w, h)))
            )
            # Blender's byte images expose display RGB here, matching the original palette pass.
            if preview:
                raw = img.copy()
                raw.scale(min(w, 1024), min(h, 1024))
                original = np.array(raw.pixels[:], dtype=np.float32).reshape(
                    raw.size[1], raw.size[0], 4
                )[:, :, :3]
                bpy.data.images.remove(raw)
            temp = img.copy()
            temp.scale(n, n)
            buf = np.empty(n * n * 4, np.float32)
            temp.pixels.foreach_get(buf)
            rgba = buf.reshape(n, n, 4)
            bpy.data.images.remove(temp)
            rgb = rgba[:, :, :3].astype(float)
            values = np.zeros((n, n, 3))
            used = np.zeros((n, n), bool)
            up = normals @ np.array([-0.22, -0.47, 0.85])
            attrs = np.column_stack([ao, up, points[:, 2] / height])
            for tri, vi in zip(coords * n, tr):
                for y, x, weights in raster([tri], n):
                    values[y, x] = weights @ attrs[vi]
                    used[y, x] = True
            if not used.any():
                continue
            # Grow the lighting across UV borders to keep mip seams clean.
            for _ in range(3):
                for axis, step in [(0, 1), (0, -1), (1, 1), (1, -1)]:
                    fill = (~used) & np.roll(used, step, axis)
                    values[fill] = np.roll(values, step, axis)[fill]
                    used |= fill
            occ, keylight, z = values.transpose(2, 0, 1)
            high = np.clip((z - 0.77) * 16, 0, 1)
            red, green, blue = rgb.transpose(2, 0, 1)
            skin = (
                np.clip((red - green - 0.023) * 10, 0, 1)
                * np.clip((green - blue + 0.01) * 16, 0, 1)
                * np.clip((green - 0.16) * 6, 0, 1)
            )
            lum = rgb @ np.array([0.299, 0.587, 0.114])
            correction = skin * settings["skin"] * strength
            rgb += (lum[:, :, None] - rgb) * correction[:, :, None] * 0.46
            rgb += correction[:, :, None] * np.array([-0.048, -0.008, 0.013])
            contrast = strength * settings["contrast"]
            rgb += ((lum - 0.59) * high * contrast * 0.52)[:, :, None]
            shade = (keylight - 0.32) * (
                0.085 + 0.128 * high
            ) * contrast - occ * settings["ao"] * strength * 1.12
            rgb = np.clip(rgb * (1 + np.clip(shade, -0.57, 0.20))[:, :, None], 0, 1)
            opts = dict(
                palette["LIGHT"],
                colours=settings["colors"],
                pixel_mm=settings["pixel"],
                dither=settings["dither"] * strength,
                grit=0.02 * strength,
            )
            # Use the same quantizer as the reference, after resampling and shading.
            out = palette["roughen"](rgb, n * size / 1000, opts, face)
            out = rgb + (out - rgb) * min(strength, 1)
            tag = f"{key}_{processed:02d}"
            pic = image_from_array(
                tag,
                out,
                rgba[:, :, 3]
                if mat.surface_render_method == "BLENDED"
                or bs.inputs["Alpha"].is_linked
                else None,
            )
            copy = mat.copy()
            copy.name = tag
            node = copy.node_tree.nodes.get(tex.name)
            node.image = pic
            node.interpolation = "Closest"
            for extra in list(copy.node_tree.nodes):
                if (
                    extra.type == "TEX_IMAGE"
                    and extra != node
                    and not any(
                        l.to_socket.name == "Alpha"
                        for o in extra.outputs
                        for l in o.links
                    )
                ):
                    copy.node_tree.nodes.remove(extra)
            slot.link = "OBJECT"
            slot.material = copy
            processed += 1
            print("Finish", ob.name, mat.name, n, flush=True)
            if preview:
                # Full, front-facing bust in Blender's -Y view.
                screen = pts[:, :, [0, 2]] * (N / (height * 0.47)) + [
                    N * 0.5,
                    -N * 0.55 / 0.47,
                ]
                for xy, tri, uvs in zip(screen, pts, coords):
                    for y, x, weights in raster([xy], N):
                        d = weights @ tri[:, 1]
                        front = d < depth[y, x]
                        y, x = y[front], x[front]
                        depth[y, x] = d[front]
                        u, v = np.clip(weights[front] @ uvs, 0, 0.999999).T
                        for shift, pixels in ((0, original), (N, out)):
                            canvas[y, x + shift] = pixels[
                                (v * len(pixels)).astype(int),
                                (u * pixels.shape[1]).astype(int),
                            ]
    if not processed:
        raise ValueError("No supported base-color UV textures on the selected rig")
    if preview:
        pic = image_from_array("Original left - finished right", canvas)
        pic.filepath_raw = str(preview)
        pic.file_format = "PNG"
        pic.save()
