"""Regression: the user's mesh (3 islands, concave piece) where 0.4.0's border snapping
folded faces. Sweeps levels x hardness with Adaptive Levels on and checks: no folded faces,
no stretched faces, no gaps at borders, polycount below the non-adaptive one.
Run: BLENDER_EXE=... ./run_blender.sh tests/verify_adaptive_fixture.py"""
import os, sys, json, importlib.util, bpy, bmesh
from mathutils.kdtree import KDTree
here = os.path.dirname(os.path.abspath(__file__))
root = os.path.join(here, "..", "extension")
spec = importlib.util.spec_from_file_location("subzone", os.path.join(root, "__init__.py"),
                                              submodule_search_locations=[root])
sz = importlib.util.module_from_spec(spec); sys.modules["subzone"] = sz; spec.loader.exec_module(sz)
sz.register()
from subzone import core

fails = []
def check(c, msg):
    print(("PASS " if c else "FAIL ") + msg)
    if not c: fails.append(msg)

bpy.ops.wm.read_homefile(use_empty=True)
d = json.load(open(os.path.join(here, "fixture_sztest.json")))
me = bpy.data.meshes.new("fx"); me.from_pydata(d["verts"], [], d["faces"]); me.update()
o = bpy.data.objects.new("fx", me); bpy.context.collection.objects.link(o)
for n in d["slots"]:
    me.materials.append(bpy.data.materials.get(n) or bpy.data.materials.new(n))
for p, mi, sm in zip(me.polygons, d["mat"], d["smooth"]):
    p.material_index = mi; p.use_smooth = sm
bpy.context.view_layer.objects.active = o; o.select_set(True)
bpy.ops.subzone.setup()
gem = next(m for m in me.materials if "Gem" in m.name)
bpy.ops.subzone.add_material(material=gem.name)
s, z = o.subzone, o.subzone.zones[0]
size = max(o.dimensions)

def measure():
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    bm = bmesh.new(); bm.from_mesh(o.evaluated_get(dg).data); bm.normal_update()
    folded = sum(1 for e in bm.edges if len(e.link_faces) == 2
                 and e.link_faces[0].normal.dot(e.link_faces[1].normal) < -0.3)
    stretch = 0.0           # per material: largest face vs that material's median
    for mi in {f.material_index for f in bm.faces}:
        areas = sorted(f.calc_area() for f in bm.faces if f.material_index == mi)
        stretch = max(stretch, areas[-1] / max(areas[len(areas) // 2], 1e-20))
    bnd = [e for e in bm.edges if len(e.link_faces) == 1]
    # gap: every open-border point must lie on some other open-border edge
    def segd(p, a, b):
        ab = b - a; t = max(0.0, min(1.0, (p - a).dot(ab) / max(ab.length_squared, 1e-20)))
        return (a + ab * t - p).length
    kd = KDTree(len(bnd))
    for i, e in enumerate(bnd): kd.insert((e.verts[0].co + e.verts[1].co) / 2, i)
    kd.balance()
    gap = 0.0
    for e in bnd:
        for v in e.verts:
            best = min((segd(v.co, bnd[j].verts[0].co, bnd[j].verts[1].co)
                        for _, j, _ in kd.find_n(v.co, 12) if bnd[j] is not e), default=0.0)
            gap = max(gap, best)
    r = len(bm.faces), folded, stretch, gap / size
    bm.free(); return r

for lv in (2, 4, 6):
    s.levels = s.render_levels = lv
    s.adaptive = False
    z.strength = 0.0
    full, f0, st0, _ = measure()
    for h in (0.1, 0.2, 0.39, 0.5, 0.7, 0.9):
        z.strength = h
        s.adaptive = True
        n, folded, stretch, gap = measure()
        tag = f"L{lv} hardness {h} (gem L{core.face_level(o, z)}): {full} -> {n} faces"
        check(folded == 0, f"{tag}: no folded faces ({folded})")
        check(stretch < max(st0 * 4, 40), f"{tag}: no stretched faces ({stretch:.1f}x median, plain {st0:.1f}x)")
        check(gap < 1e-6, f"{tag}: borders closed ({gap:.1e} x size)")
        check(n <= full, f"{tag}: not more faces than without adaptive")

print("\n%d FAIL(S)" % len(fails) if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
