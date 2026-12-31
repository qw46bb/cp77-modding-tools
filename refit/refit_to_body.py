"""Refit a garment to a reshaped body, in Blender (headless or from the Text editor).

You have the base body the garment was made for, the new body shape, and the
garment. For every garment vertex the script takes how the nearest base-body
points moved (base -> target), applies that with a distance falloff, smooths
the result, then pushes out any vertex still inside the target body.

Kept as they are: skin weights, UVs, materials, object names, custom normals.
Each vertex is limited to 4 bone influences (the Cyberpunk 2077 limit) and
renormalised. Shape keys are removed before export (stale morphs break import).

    blender --background --factory-startup --python refit_to_body.py -- \\
        garment.glb base_body.glb target_body.glb out.glb \\
        [--sigma 0.06] [--offset 0.004] [--smooth 4]

GLBs are the ones exported/imported by WolvenKit or the Cyberpunk Blender IO
Suite. Blender 3.6 / 4.x. The body meshes need outward-facing normals.
"""
import argparse
import math
import sys
from collections import defaultdict

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

MAX_BONES = 4


def world_points(objs):
    pts = []
    for ob in objs:
        mw = ob.matrix_world
        pts.extend(mw @ v.co for v in ob.data.vertices)
    return pts


def body_bvh(objs):
    verts, polys = [], []
    for ob in objs:
        mw, base = ob.matrix_world, len(verts)
        verts.extend(mw @ v.co for v in ob.data.vertices)
        polys.extend(tuple(base + i for i in p.vertices) for p in ob.data.polygons)
    return BVHTree.FromPolygons(verts, polys, all_triangles=False, epsilon=0.0)


def limit_bones(ob, max_bones=MAX_BONES):
    """Keep the strongest `max_bones` groups per vertex and renormalise. Returns vertices changed."""
    removals = defaultdict(list)
    changed = 0
    for v in ob.data.vertices:
        groups = sorted(((g.weight, g.group) for g in v.groups), reverse=True)
        if len(groups) <= max_bones:
            continue
        changed += 1
        keep = groups[:max_bones]
        total = sum(w for w, _ in keep)
        for w, gi in keep:
            ob.vertex_groups[gi].add([v.index], w / total if total > 0 else 1.0 / max_bones, 'REPLACE')
        for _, gi in groups[max_bones:]:
            removals[gi].append(v.index)
    for gi, idx in removals.items():
        ob.vertex_groups[gi].remove(idx)
    return changed


def refit(garments, base, target, sigma=0.06, offset=0.004, smooth=4, smooth_factor=0.3):
    """Move garment vertices in place. Returns a small report dict."""
    base_pts = world_points(base)
    kd = KDTree(len(base_pts))
    for i, p in enumerate(base_pts):
        kd.insert(p, i)
    kd.balance()

    bvh = body_bvh(target)
    disp = []
    for p in base_pts:
        loc, _n, _i, _d = bvh.find_nearest(p)
        disp.append(loc - p if loc is not None else Vector())

    report = {"moved": 0, "pushed_out": 0, "max_move_mm": 0.0, "bones_limited": 0}
    for ob in garments:
        me, mw = ob.data, ob.matrix_world
        mi = mw.inverted()
        start = [mw @ v.co for v in me.vertices]

        steps = []
        for p in start:
            hits = kd.find_n(p, 4)
            num, den = Vector(), 0.0
            for _q, j, d in hits:
                w = 1.0 / max(d * d, 1e-10)
                num += disp[j] * w
                den += w
            fall = math.exp(-((hits[0][2] / sigma) ** 2))
            steps.append(num / den * fall)
            if fall > 0.01:
                report["moved"] += 1

        if smooth > 0:
            adj = defaultdict(list)
            for e in me.edges:
                a, b = e.vertices
                adj[a].append(b)
                adj[b].append(a)
            for _ in range(smooth):
                steps = [s if not adj[i] else
                         s * (1 - smooth_factor) + sum((steps[j] for j in adj[i]), Vector()) / len(adj[i]) * smooth_factor
                         for i, s in enumerate(steps)]

        for i, v in enumerate(me.vertices):
            p = start[i] + steps[i]
            loc, nrm, _idx, dist = bvh.find_nearest(p, sigma)
            if loc is not None:
                signed = (p - loc).dot(nrm)
                if signed < offset:
                    p = p + nrm * (offset - signed)
                    report["pushed_out"] += 1
            report["max_move_mm"] = max(report["max_move_mm"], (p - start[i]).length * 1000)
            v.co = mi @ p
        me.update()
        report["bones_limited"] += limit_bones(ob)
    return report


def import_glb(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    return [o for o in bpy.data.objects if o not in before]


def meshes(objs):
    return [o for o in objs if o.type == 'MESH']


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(prog="refit_to_body.py")
    ap.add_argument("garment")
    ap.add_argument("base_body")
    ap.add_argument("target_body")
    ap.add_argument("out")
    ap.add_argument("--sigma", type=float, default=0.06, help="falloff radius in metres (default 0.06)")
    ap.add_argument("--offset", type=float, default=0.004, help="min gap over the body in metres (default 0.004)")
    ap.add_argument("--smooth", type=int, default=4, help="smoothing passes (default 4, 0 = off)")
    a = ap.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    garment = import_glb(a.garment)
    base = meshes(import_glb(a.base_body))
    target = meshes(import_glb(a.target_body))
    if not base or not target or not meshes(garment):
        sys.exit("refit: a GLB has no mesh")

    rep = refit(meshes(garment), base, target, a.sigma, a.offset, a.smooth)
    print("refit: moved %(moved)d, pushed out %(pushed_out)d, max %(max_move_mm).1f mm, "
          "4-bone limit on %(bones_limited)d vertices" % rep)

    for ob in meshes(garment):
        if ob.data.shape_keys:
            ob.shape_key_clear()
    keep = set(garment)
    for ob in list(bpy.data.objects):
        if ob not in keep:
            bpy.data.objects.remove(ob, do_unlink=True)
    bpy.ops.export_scene.gltf(filepath=a.out, export_format='GLB', use_selection=False,
                              export_apply=False, export_skins=True, export_tangents=True)
    print("refit: wrote " + a.out)


if __name__ == "__main__":
    main()
