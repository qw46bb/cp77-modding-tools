"""Self-test with spheres, no game files needed:

    blender --background --factory-startup --python test_refit_to_body.py
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from refit_to_body import refit  # noqa: E402

bpy.ops.wm.read_factory_settings(use_empty=True)


def sphere(name, r):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, segments=48, ring_count=24)
    ob = bpy.context.active_object
    ob.name = name
    return ob


base = sphere("base", 0.10)
target = sphere("target", 0.12)        # body grew 2 cm
garment = sphere("garment", 0.103)     # 3 mm over the old body
garment.location.x = 0.0               # same centre

# one vertex with 6 bone influences
groups = [garment.vertex_groups.new(name="b%d" % i) for i in range(6)]
for i, g in enumerate(groups):
    g.add([0], 0.1 * (i + 1), 'REPLACE')

rep = refit([garment], [base], [target], sigma=0.06, offset=0.004, smooth=2)

r_min = min(v.co.length for v in garment.data.vertices)
assert r_min >= 0.12 + 0.004 - 0.002, "garment still inside the body: r_min=%.4f" % r_min
assert rep["max_move_mm"] < 30, rep

v0 = garment.data.vertices[0]
ws = sorted((g.weight for g in v0.groups), reverse=True)
assert len(ws) == 4, ws
assert abs(sum(ws) - 1.0) < 1e-5, ws
assert rep["bones_limited"] == 1, rep
print("ok", rep, "r_min=%.4f" % r_min)
