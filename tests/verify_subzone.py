"""Headless check: material zones, selection zones, hard keeps shape + flat shading,
per-zone levels, enable toggle, takeover/restore of an existing Subdivision modifier,
duplicates get their own tree, Apply.
Run: BLENDER_EXE=... ./run_blender.sh tests/verify_subzone.py"""
import os, sys, importlib.util, bpy
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "extension")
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
metal = bpy.data.materials.new("Metal"); gem = bpy.data.materials.new("Gem")

def cube(name, loc):
    bpy.ops.mesh.primitive_cube_add(size=2, location=loc)
    o = bpy.context.active_object; o.name = name
    o.data.materials.append(metal); o.data.materials.append(gem)
    for p in o.data.polygons:
        p.use_smooth = True
        p.material_index = 1 if p.normal.z > 0.9 else 0   # top face = gem
    return o

def ev(o):
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    e = o.evaluated_get(dg); m = e.to_mesh()
    faces = [(p.material_index, p.use_smooth, [m.vertices[i].co.copy() for i in p.vertices])
             for p in m.polygons]
    e.to_mesh_clear()
    return faces

def select_only(o):
    for x in bpy.context.view_layer.objects: x.select_set(False)
    o.select_set(True); bpy.context.view_layer.objects.active = o

# ---------- 1. material zone, smooth/hard
a = cube("A", (0, 0, 0)); select_only(a)
bpy.ops.subzone.setup()
s = a.subzone
check(core.get_mod(a) is not None and s.node_group is not None, "setup adds modifier + tree")
f = ev(a)
check(len(f) == 6 * 16, f"level 2 everywhere -> 96 faces (got {len(f)})")
check(max(abs(v.x) for _, _, vs in f for v in vs) < 0.95, "rest of mesh is smoothed (shrinks)")

bpy.ops.subzone.add_material(material="Gem")
z = s.zones[0]
check(z.material == gem and z.behavior == "HARD", "zone from material, defaults to Hard")
f = ev(a)
top = [vs for mi, _, vs in f if mi == 1]
check(all(abs(v.z - 1) < 1e-5 for vs in top for v in vs), "hard zone stays on its plane")
xs = [v.x for vs in top for v in vs]; ys = [v.y for vs in top for v in vs]
check(max(xs) > 1 - 1e-5 and min(ys) < -1 + 1e-5, "hard zone keeps its corners")
check(all(not sm for mi, sm, _ in f if mi == 1) and all(sm for mi, sm, _ in f if mi == 0),
      "hard zone shaded flat, rest stays smooth")
check(not any(n.startswith(".subzone") for n in
              a.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.attributes.keys()),
      "temporary flat attribute removed from output")

z.flat = False
check(all(sm for _, sm, _ in ev(a)), "flat shading off -> smooth")
z.flat = True
z.strength = 0.5
top = [vs for mi, _, vs in ev(a) if mi == 1]
check(max(v.x for vs in top for v in vs) < 1 - 1e-4, "hardness 0.5 rounds the zone a little")
z.strength = 1.0

z.behavior = "SMOOTH"
check(max(abs(v.x) for _, _, vs in ev(a) for v in vs) < 0.95, "zone set to Smooth -> all smooth")
z.behavior = "HARD"

# rest of mesh hard + gem smooth
s.base_behavior = "HARD"; z.behavior = "SMOOTH"
f = ev(a)
side = [v for mi, _, vs in f if mi == 0 for v in vs]
check(max(abs(v.x) for v in side) > 1 - 1e-5, "rest of mesh = Hard keeps the box sides")
s.base_behavior = "SMOOTH"; z.behavior = "HARD"

# enable toggle
s.enabled = False
check(len(ev(a)) == 6, "switching off shows the original mesh")
s.enabled = True
check(len(ev(a)) == 81, "switching on again (hard gem face stays 1 polygon)")

# hard faces are not subdivided for nothing
check(sum(1 for mi, _, _ in ev(a) if mi == 1) == 1, "fully hard zone keeps its original polygon")
s.optimize_hard = False
check(len(ev(a)) == 96, "optimisation off -> hard zone subdivided like before")
top_full = sorted(round(v.z, 5) for mi, _, vs in ev(a) if mi == 1 for v in vs)
s.optimize_hard = True
side_opt = sorted((round(v.x, 4), round(v.y, 4), round(v.z, 4)) for mi, _, vs in ev(a) if mi == 0 for v in vs)
s.optimize_hard = False
side_full = sorted((round(v.x, 4), round(v.y, 4), round(v.z, 4)) for mi, _, vs in ev(a) if mi == 0 for v in vs)
s.optimize_hard = True
check(side_opt == side_full, "smooth faces identical with and without the optimisation")
z.strength = 0.9
check(sum(1 for mi, _, _ in ev(a) if mi == 1) == 16, "hardness < 1 still subdivides (it must round)")
z.strength = 1.0
def edge_users(o):
    import bmesh
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    bm = bmesh.new(); bm.from_mesh(o.evaluated_get(dg).data)
    r = (sum(1 for e in bm.edges if len(e.link_faces) == 1), sum(1 for e in bm.edges if len(e.link_faces) > 2),
         sum(1 for v in bm.verts if not v.link_edges))
    bm.free(); return r


select_only(a)
check(edge_users(a)[1:] == (0, 0), "live result: no non-manifold edges or loose points")

# ---------- 2. selection zone in edit mode
b = cube("B", (5, 0, 0)); select_only(b)
bpy.ops.subzone.setup()
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_mode(type="FACE")
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for p in b.data.polygons: p.select = p.normal.x > 0.9          # +X side face
bpy.ops.object.mode_set(mode="EDIT")
r = bpy.ops.subzone.add_selection()
check(r == {"FINISHED"} and b.subzone.zones[0].source == "SELECTION", "zone from edit-mode selection")
bpy.ops.object.mode_set(mode="OBJECT")
attr = b.subzone.zones[0].attr
check(attr in b.data.attributes, f"selection stored as face attribute '{attr}'")
f = ev(b)
xs = [v.x for _, sm, vs in f if not sm for v in vs]
check(xs and all(abs(x - 1) < 1e-5 for x in xs), "selected face kept hard + flat")
fy = [v.y for _, sm, vs in f if not sm for v in vs]
check(max(fy) > 1 - 1e-5 and min(fy) < -1 + 1e-5, "selected face keeps its corners")
# assign one more face (+Y) in edit mode
bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for p in b.data.polygons: p.select = p.normal.y > 0.9
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.subzone.assign()
bpy.ops.object.mode_set(mode="OBJECT")
check(sum(1 for d in b.data.attributes[attr].data if d.value) == 2, "assign adds faces to zone")
flat = [vs for _, sm, vs in ev(b) if not sm]
check(any(abs(v.y - 1) < 1e-5 for vs in flat for v in vs), "assigned face is hard too")

# ---------- 3. per-zone levels
s.mode = "PER_ZONE"; s.levels = s.render_levels = 3; z.level = 1
f = ev(a)
check(len(f) == 5 * 64 + 1, f"per-zone: 5 faces @L3 + fully hard gem kept = 321 (got {len(f)})")
z.strength = 0.9
f = ev(a)
check(len(f) == 5 * 64 + 4, f"per-zone: gem (hardness 0.9) @L1 = 324 (got {len(f)})")

s.levels = 2
check(len(ev(a)) == 5 * 16 + 4, "viewport level caps zone levels")
z.strength = 1.0
s.mode = "SMOOTH_HARD"; s.levels = s.render_levels = 2

# ---------- 4. takeover of an existing Subdivision modifier
c = cube("C", (10, 0, 0)); select_only(c)
sub = c.modifiers.new("Subdivision", "SUBSURF"); sub.levels, sub.render_levels = 1, 3
bpy.ops.subzone.setup()
check(not sub.show_viewport and not sub.show_render, "existing Subdivision switched off")
check(c.subzone.levels == 1 and c.subzone.render_levels == 3, "its levels copied")
check([m.name for m in c.modifiers] == ["Subdivision", "Sub D Zone"], "Sub D Zone placed after it")
core.remove(c)
check(sub.show_viewport and sub.show_render and core.get_mod(c) is None, "Remove gives it back")
check(not any(ng.get(core.TAG) and ng.users == 0 for ng in bpy.data.node_groups),
      "Remove leaves no orphan tree")

# ---------- 5. duplicates get their own tree
select_only(a)
bpy.ops.object.duplicate()
d = bpy.context.active_object
d.subzone.zones[0].behavior = "SMOOTH"
check(d.subzone.node_group is not a.subzone.node_group, "duplicate gets its own tree on edit")
check(any(not sm for _, sm, _ in ev(a)), "original unaffected by duplicate's edit")

# ---------- 6. apply
select_only(b)
sd = next(n for n in b.subzone.node_group.nodes if n.bl_idname == "GeometryNodeSubdivisionSurface")
print("menu sockets:", sd.inputs["UV Smooth"].default_value, sd.inputs["Boundary Smooth"].default_value)
check(sd.inputs["UV Smooth"].default_value == "Keep Boundaries"
      and sd.inputs["Boundary Smooth"].default_value == "All", "UV/boundary smooth match modifier defaults")
b.subzone.uv_smooth = "SMOOTH_ALL"
sd = next(n for n in b.subzone.node_group.nodes if n.bl_idname == "GeometryNodeSubdivisionSurface")
check(sd.inputs["UV Smooth"].default_value == "All", "UV smooth setting reaches the node")
core.apply(b)
import bmesh
bm = bmesh.new(); bm.from_mesh(b.data)
holes = sum(1 for e in bm.edges if len(e.link_faces) != 2)
loose = sum(1 for v in bm.verts if not v.link_edges)
ngons = sorted(len(f.verts) for f in bm.faces if len(f.verts) > 4)
bm.free()
print("apply:", len(b.data.polygons), "faces, ngons", ngons, "holes", holes, "loose", loose)
check(len(b.data.polygons) == 4 * 16 + 2 and core.get_mod(b) is None,
      f"apply: 4 smooth sides x16 + 2 hard n-gons = 66 faces (got {len(b.data.polygons)})")
check(holes == 0 and loose == 0, "applied mesh is watertight, no loose points")
check(ngons == [13, 13], f"hard faces: n-gons with border points only where smooth (got {ngons})")
check(not any(k.startswith(core.ATTR_PREFIX) for k in b.data.attributes.keys()), "apply drops zone attributes")

# ---------- 7. edge zones
e = cube("E", (15, 0, 0)); select_only(e)
bpy.ops.subzone.setup()
def ridge(o):   # how close the +X+Z corner edge stays to its original position
    return max(v.x + v.z for _, _, vs in ev(o) for v in vs)
before = ridge(e)
bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_mode(type="EDGE")
bpy.ops.mesh.select_all(action="DESELECT"); bpy.ops.object.mode_set(mode="OBJECT")
for ed in e.data.edges:
    a_, b_ = (e.data.vertices[i].co for i in ed.vertices)
    ed.select = a_.x > .9 and b_.x > .9 and a_.z > .9 and b_.z > .9
bpy.ops.object.mode_set(mode="EDIT")
r = bpy.ops.subzone.add_selection(edges=True)
bpy.ops.object.mode_set(mode="OBJECT")
ez = e.subzone.zones[0]
check(r == {"FINISHED"} and ez.source == "EDGES" and ez.behavior == "HARD", "edge zone from edge selection")
check(e.data.attributes[ez.attr].domain == "EDGE", "edge zone stored on the EDGE domain")
after = ridge(e)
check(before < 1.9 and after > 2 - 1e-4, f"edge zone keeps the ridge sharp ({before:.3f} -> {after:.4f})")
dg = bpy.context.evaluated_depsgraph_get(); dg.update()
em = e.evaluated_get(dg).data
sharp = em.attributes.get("sharp_edge")
check(sharp is not None and any(d.value for d in sharp.data), "edge zone marks sharp shading")
check(".subzone_sharp" not in em.attributes, "temporary sharp attribute removed")
ez.pin_ends = False
check(1.5 < ridge(e) < 2 - 1e-3, "pin ends off -> open chain shrinks like a normal crease")
ez.pin_ends = True
ez.behavior = "SMOOTH"
check(ridge(e) < 1.9, "edge zone set to Smooth -> ridge rounds again")
ez.behavior = "HARD"
e.subzone.mode = "PER_ZONE"; e.subzone.levels = e.subzone.render_levels = 2
check(len(ev(e)) == 96 and ridge(e) > 2 - 1e-4, "edge zones ignored for per-zone levels, still sharp")
e.subzone.mode = "SMOOTH_HARD"

# ---------- 8. rules
def pmat(name, **inp):
    m = bpy.data.materials.new(name); m.use_nodes = True
    pr = m.node_tree.nodes["Principled BSDF"]
    for k, v in inp.items(): pr.inputs[k].default_value = v
    return m
mats = [pmat("Diamond Cut"), pmat("Clear", **{"Transmission Weight": 1.0}),
        pmat("Gold 18k", Metallic=1.0), pmat("Cord")]
bpy.ops.mesh.primitive_cube_add(size=2, location=(20, 0, 0)); rob = bpy.context.active_object
for m in mats: rob.data.materials.append(m)
for i, p in enumerate(rob.data.polygons): p.material_index = i % 4
select_only(rob)
bpy.ops.subzone.rules_default()
rules = bpy.context.scene.subzone_rules.rules
check([x.name for x in rules] == ["Gems by name", "Glass / transmissive"], "jewelry defaults: no metal rule")
bpy.ops.subzone.apply_rules()
zs = {z.material.name: z for z in rob.subzone.zones}
check(core.get_mod(rob) is not None, "apply rules adds SubZone where missing")
check(set(zs) == {"Diamond Cut", "Clear"}, f"zones for gems only, metal left to Rest of Mesh ({sorted(zs)})")
check(zs["Diamond Cut"].behavior == "HARD" and zs["Clear"].behavior == "HARD", "behaviors follow the rules")
check(rob.subzone.base_behavior == "SMOOTH", "metal faces smoothed by Rest of Mesh")
check(all(z.from_rule for z in rob.subzone.zones), "zones flagged as rule-made")
bpy.ops.subzone.apply_rules()
check(len(rob.subzone.zones) == 2, "re-applying makes no duplicates")
zs["Clear"].strength = 0.5                   # hand edit -> taken over
check(not zs["Clear"].from_rule, "editing a rule zone takes it over")
rules[0].strength = 0.7; rules[1].strength = 0.9
bpy.ops.subzone.apply_rules()
zs = {z.material.name: z for z in rob.subzone.zones}
check(abs(zs["Clear"].strength - 0.5) < 1e-6, "hand-edited zone left alone by rules")
check(abs(zs["Diamond Cut"].strength - 0.7) < 1e-6, "rule change updates rule-made zones")
rules[0].enabled = False
bpy.ops.subzone.apply_rules()
check("Diamond Cut" not in {z.material.name for z in rob.subzone.zones}, "disabled rule -> its zone removed")
check(core.classify(mats[1]) == {"GEM"} and core.classify(mats[2]) == {"METAL"}, "classify gem / metal")

# ---------- 9. multi-object setup + copy
bpy.ops.mesh.primitive_cube_add(size=2, location=(25, 0, 0)); m1 = bpy.context.active_object
bpy.ops.mesh.primitive_cube_add(size=2, location=(30, 0, 0)); m2 = bpy.context.active_object
for x in bpy.context.view_layer.objects: x.select_set(x in (m1, m2))
bpy.context.view_layer.objects.active = m1
bpy.ops.subzone.setup()
check(core.get_mod(m1) is not None and core.get_mod(m2) is not None, "setup adds SubZone to all selected")

b2 = cube("B2", (35, 0, 0))                      # same topology as B, has Metal/Gem
c2 = cube("C2", (40, 0, 0)); c2.data.materials.clear(); c2.data.materials.append(metal)
bpy.ops.mesh.primitive_ico_sphere_add(location=(45, 0, 0)); ico = bpy.context.active_object
ico.data.materials.append(gem)
src = cube("SRC", (50, 0, 0)); select_only(src); bpy.ops.subzone.setup()
bpy.ops.subzone.add_material(material="Gem")
for p in src.data.polygons: p.select = p.normal.x > 0.9
bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_mode(type="FACE")
bpy.ops.subzone.add_selection(); bpy.ops.object.mode_set(mode="OBJECT")
src.subzone.render_levels = 3; src.subzone.zones[0].strength = 0.8
for x in bpy.context.view_layer.objects: x.select_set(x in (src, b2, c2, ico))
bpy.context.view_layer.objects.active = src
r = bpy.ops.subzone.copy_to_selected()
check(r == {"FINISHED"}, "copy to selected runs")
check(len(b2.subzone.zones) == 2 and b2.subzone.render_levels == 3
      and abs(b2.subzone.zones[0].strength - 0.8) < 1e-6, "same-topology object gets every zone + settings")
fa = b2.data.attributes.get(b2.subzone.zones[1].attr)
check(fa is not None and [d.value for d in fa.data] == [d.value for d in src.data.attributes[src.subzone.zones[1].attr].data],
      "face zone data copied")
check(len(c2.subzone.zones) == 1 and c2.subzone.zones[0].source == "SELECTION",
      "object without the material: material zone skipped")
check(len(ico.subzone.zones) == 1 and ico.subzone.zones[0].source == "MATERIAL",
      "different topology: face zone skipped, material zone kept")
check(len(ev(b2)) == len(ev(src)), "copied object evaluates like the source")

# ---------- 10. adaptive levels from hardness
ad = cube("AD", (60, 0, 0)); select_only(ad)
bpy.ops.subzone.setup()
bpy.ops.subzone.add_material(material="Gem")
sa, za = ad.subzone, ad.subzone.zones[0]
sa.levels = sa.render_levels = 4
za.strength = 0.5
check(len(ev(ad)) == 6 * 256, "adaptive off: half-hard zone at full level 4")
sa.adaptive = True
check(core.face_level(ad, za) == 2, "adaptive: hardness 0.5 at level 4 -> level 2")
f = ev(ad)
check(len(f) == 5 * 256 + 16, f"adaptive: gem face 16 polys instead of 256 (got {len(f)})")
za.strength = 0.9
check(core.face_level(ad, za) == 1 and len(ev(ad)) == 5 * 256 + 4, "hardness 0.9 -> min level 1")
sa.adaptive_min = 2
check(core.face_level(ad, za) == 2, "min level respected")
sa.adaptive_min = 1
za.strength = 1.0
check(len(ev(ad)) == 5 * 256 + 1, "hardness 1 still kept unsubdivided")
za.strength = 0.0
check(core.face_level(ad, za) == 4, "hardness 0 -> full level")
za.strength = 0.5
top = [vs for mi, _, vs in ev(ad) if mi == 1]
check(all(abs(v.z - 1) < 0.05 for vs in top for v in vs), "adaptive zone keeps its shape (on the plane)")
check(edge_users(ad)[1:] == (0, 0), "adaptive: no non-manifold edges or loose points")
def max_gap(o):
    import bmesh
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    bm = bmesh.new(); bm.from_mesh(o.evaluated_get(dg).data)
    bnd = [e for e in bm.edges if len(e.link_faces) == 1]
    def segd(p_, a_, b_):
        ab = b_ - a_; t = max(0.0, min(1.0, (p_ - a_).dot(ab) / max(ab.length_squared, 1e-20)))
        return (a_ + ab * t - p_).length
    g = 0.0
    for e in bnd:
        other = [f for f in bnd if f.link_faces[0].material_index != e.link_faces[0].material_index]
        for v in e.verts:
            g = max(g, min((segd(v.co, f.verts[0].co, f.verts[1].co) for f in other), default=0))
    bm.free(); return g
for lv, h in ((4, 0.25), (4, 0.5), (5, 0.75)):
    sa.levels = sa.render_levels = lv; za.strength = h
    g_ = max_gap(ad); check(g_ < 1e-5, f"adaptive L{lv} hardness {h}: no gap at the zone border ({g_:.2e} m on a 2 m cube)")
sa.mode = "PER_ZONE"; za.level = 1
g_ = max_gap(ad); check(g_ < 1e-5, f"per-zone levels: no gap at the zone border ({g_:.2e} m)")
sa.mode = "SMOOTH_HARD"; sa.levels = sa.render_levels = 4; za.strength = 0.5
sa.levels = 2
check(len(ev(ad)) == 5 * 16 + 16, "viewport level caps adaptive pieces too")
sa.mode = "PER_ZONE"; za.level = 3; sa.levels = 4
check(core.face_level(ad, za) == 3, "Per-Zone mode uses the zone's own level, not adaptive")
sa.mode = "SMOOTH_HARD"

# ---------- legacy: a scene saved before the rename
bpy.ops.mesh.primitive_cube_add()
lg = bpy.context.active_object
bpy.ops.subzone.setup()
core.get_mod(lg).name = "SubZone"
lg.subzone.node_group.name = "SubZone · " + lg.name
check(core.get_mod(lg) is not None, "old 'SubZone' modifier still found")
lg.subzone.levels = 1
check([m.name for m in lg.modifiers] == ["Sub D Zone"], "old modifier renamed to 'Sub D Zone' on rebuild")
check(lg.subzone.node_group.name.startswith("Sub D Zone · "), "old node group renamed")
check(len(lg.modifiers) == 1, "no second modifier added")

print("\n%d FAIL(S)" % len(fails) if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
