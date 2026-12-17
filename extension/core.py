"""Sub D Zone core: builds the per-object Geometry Nodes tree from the zone list and manages
zone face attributes. No UI here."""
import bpy
import bmesh

MOD_NAME = "Sub D Zone"
OLD_MOD_NAMES = ("SubZone",)        # before the 0.4.2 rename: still found, renamed on use
GROUP_PREFIX, OLD_GROUP_PREFIX = "Sub D Zone · ", "SubZone · "
TAG = "subzone"                 # custom prop on node groups we own
ATTR_PREFIX = "subzone_"        # face INT attributes for selection zones
FLAT_ATTR = ".subzone_flat"     # temporary, removed again inside the tree
SHARP_ATTR = ".subzone_sharp"   # temporary edge flag for sharp shading of edge zones
CE_ATTR, CV_ATTR = ".subzone_ce", ".subzone_cv"   # creases baked before faces are split off
KEEP_ATTR, ORIG_ATTR = "subzone__keep", "subzone__fid"    # Apply only: dissolve bookkeeping
LVL_ATTR, PIN_ATTR = ".subzone_lvl", ".subzone_pin"   # staged levels: face level, cut pins
KEEP_MIN = 0.999   # Hard zones at least this hard skip subdivision (shape is identical)
MERGE_DIST = 1e-6
# Subdivision node menu sockets take display names, not identifiers
MENU_NAMES = {"NONE": "None", "PRESERVE_CORNERS": "Keep Corners",
              "PRESERVE_CORNERS_AND_JUNCTIONS": "Keep Corners, Junctions",
              "PRESERVE_CORNERS_JUNCTIONS_AND_CONCAVE": "Keep Corners, Junctions, Concave",
              "PRESERVE_BOUNDARIES": "Keep Boundaries", "SMOOTH_ALL": "All", "ALL": "All"}


# ------------------------------------------------------------------ attributes
SUSPEND = [0]   # >0 while we set many props at once: property updates skip rebuilds

DOMAIN = {"SELECTION": "FACE", "EDGES": "EDGE"}


def _elems(bm, domain):
    return bm.faces if domain == "FACE" else bm.edges


def _mesh_elems(me, domain):
    return me.polygons if domain == "FACE" else me.edges


def zone_attr_get(obj, name, domain="FACE", create=False):
    """Return (bm, layer) in edit mode or (None, attribute) in object mode."""
    me = obj.data
    if obj.mode == "EDIT":
        bm = bmesh.from_edit_mesh(me)
        layers = _elems(bm, domain).layers.int
        lay = layers.get(name)
        if lay is None and create:
            lay = layers.new(name)
        return bm, lay
    a = me.attributes.get(name)
    if a is None and create:
        a = me.attributes.new(name, "INT", domain)
    return None, a


def zone_attr_set_selected(obj, name, value, domain="FACE"):
    """Set the attribute on selected faces/edges to value. Returns elements changed."""
    bm, lay = zone_attr_get(obj, name, domain, create=True)
    n = 0
    if bm is not None:
        for e in _elems(bm, domain):
            if e.select:
                e[lay] = value
                n += 1
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
    else:
        for e in _mesh_elems(obj.data, domain):
            if e.select:
                lay.data[e.index].value = value
                n += 1
    return n


def zone_test(obj, zone):
    """Membership test for faces (material/selection zones) or edges (edge zones)."""
    if zone.source == "MATERIAL":
        idx = {i for i, sl in enumerate(obj.material_slots)
               if sl.material is not None and sl.material == zone.material}
        return lambda f: f.material_index in idx
    bm, lay = zone_attr_get(obj, zone.attr, DOMAIN[zone.source])
    if lay is None:
        return lambda f: False
    if bm is not None:
        return lambda f: f[lay] != 0
    data = lay.data
    return lambda f: data[f.index].value != 0


def select_zone(obj, zone, state=True):
    test = zone_test(obj, zone)
    domain = "EDGE" if zone.source == "EDGES" else "FACE"
    if obj.mode == "EDIT":
        bm = bmesh.from_edit_mesh(obj.data)
        for e in _elems(bm, domain):
            if test(e):
                e.select_set(state)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
    else:
        for e in _mesh_elems(obj.data, domain):
            if test(e):
                e.select = state


def zone_attr_remove(obj, name, domain="FACE"):
    me = obj.data
    if obj.mode == "EDIT":
        bm = bmesh.from_edit_mesh(me)
        layers = _elems(bm, domain).layers.int
        lay = layers.get(name)
        if lay is not None:
            layers.remove(lay)
            bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
    else:
        a = me.attributes.get(name)
        if a is not None:
            me.attributes.remove(a)


# ------------------------------------------------------------------ modifier
def get_mod(obj):
    for name in (MOD_NAME,) + OLD_MOD_NAMES:
        m = obj.modifiers.get(name)
        if m is not None and m.type == "NODES":
            return m
    return None


def ensure_mod(obj):
    s = obj.subzone
    mod = get_mod(obj)
    if mod is not None and mod.name != MOD_NAME:       # scene from before the rename
        mod.name = MOD_NAME
    if mod is None:
        mod = obj.modifiers.new(MOD_NAME, "NODES")
        mod.show_on_cage = False
        # take over an existing Subdivision Surface modifier: copy levels, disable it,
        # remember it so Remove can give it back exactly as it was
        sub = next((m for m in obj.modifiers if m.type == "SUBSURF"), None)
        if sub is not None:
            s.levels, s.render_levels = sub.levels, sub.render_levels
            s.replaced_mod = sub.name
            s.replaced_state = int(sub.show_viewport) | (int(sub.show_render) << 1)
            sub.show_viewport = sub.show_render = False
            i = list(obj.modifiers).index(sub)
            with bpy.context.temp_override(object=obj):
                bpy.ops.object.modifier_move_to_index(modifier=MOD_NAME, index=i + 1)
    ng = s.node_group
    if ng is None or not ng.get(TAG):
        ng = bpy.data.node_groups.new(f"{GROUP_PREFIX}{obj.name}", "GeometryNodeTree")
        ng[TAG] = True
        s.node_group = ng
    if ng.name.startswith(OLD_GROUP_PREFIX):
        ng.name = GROUP_PREFIX + ng.name[len(OLD_GROUP_PREFIX):]
    mod.node_group = ng
    return mod


def shared_elsewhere(obj, ng):
    for o in bpy.data.objects:
        if o is obj:
            continue
        m = get_mod(o)
        if m is not None and getattr(m, "node_group", None) is ng:
            return True
    return False


def remove(obj, drop_attrs=True):
    s = obj.subzone
    mod = get_mod(obj)
    if mod is not None:
        obj.modifiers.remove(mod)
    ng = s.node_group
    s.node_group = None
    if ng is not None and ng.users == 0:
        bpy.data.node_groups.remove(ng)
    if s.replaced_mod:
        sub = obj.modifiers.get(s.replaced_mod)
        if sub is not None:
            sub.show_viewport = bool(s.replaced_state & 1)
            sub.show_render = bool(s.replaced_state & 2)
        s.replaced_mod = ""
    if drop_attrs:
        for z in s.zones:
            if z.source in DOMAIN and z.attr:
                zone_attr_remove(obj, z.attr, DOMAIN[z.source])
        s.zones.clear()


def apply(obj):
    """Bake the result into the mesh (destructive, user-confirmed in the UI)."""
    mod = get_mod(obj)
    if mod is None:
        return False
    use_keep = uses_keep(obj)
    rebuild(obj, for_apply=use_keep)
    with bpy.context.temp_override(object=obj, active_object=obj):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    if use_keep:
        dissolve_kept(obj)
    obj.subzone.replaced_mod = ""   # result already subdivided: keep the old modifier off
    remove(obj, drop_attrs=True)
    return True


def dissolve_kept(obj):
    """After Apply: merge the subdivided pieces of each fully hard face back into one
    n-gon. Border points shared with smooth faces stay, so the mesh is watertight."""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    keep = bm.faces.layers.int.get(KEEP_ATTR)
    fid = bm.faces.layers.int.get(ORIG_ATTR)
    if keep is not None and fid is not None:
        inner = []
        for e in bm.edges:
            lf = e.link_faces
            if len(lf) == 2 and lf[0][keep] and lf[1][keep] and lf[0][fid] == lf[1][fid]:
                inner.append(e)
        if inner:
            bmesh.ops.dissolve_edges(bm, edges=inner, use_verts=False, use_face_split=False)

        def straight(v):
            a, c = (e.other_vert(v).co - v.co for e in v.link_edges)
            la, lc = a.length, c.length
            return la > 0 and lc > 0 and a.dot(c) / (la * lc) < -0.99999

        # points left in the middle of an original hard/hard edge: exactly two collinear
        # edges and only hard faces around -> not needed (real corners are never straight)
        mids = [v for v in bm.verts if len(v.link_edges) == 2 and v.link_faces
                and all(f[keep] for f in v.link_faces) and straight(v)]
        if mids:
            bmesh.ops.dissolve_verts(bm, verts=mids)
        loose = [v for v in bm.verts if not v.link_edges]   # old face-interior points
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(me)
    bm.free()
    for n in (KEEP_ATTR, ORIG_ATTR):
        a = me.attributes.get(n)
        if a is not None:
            me.attributes.remove(a)


# ------------------------------------------------------------------ tree build
class _B:
    """Tiny node-building helper with automatic layout columns."""

    def __init__(self, ng):
        self.ng, self.nodes, self.links = ng, ng.nodes, ng.links
        self.col = {}

    def n(self, t, col=0, **props):
        node = self.nodes.new(t)
        row = self.col.get(col, 0)
        self.col[col] = row + 1
        node.location = (col * 220, -row * 170)
        for k, v in props.items():
            setattr(node, k, v)
        return node

    def link(self, a, b):
        self.links.new(a, b)


def _zone_field(b, zone):
    """Boolean face field: is this face in the zone?"""
    if zone.source == "MATERIAL":
        n = b.n("GeometryNodeMaterialSelection", 0)
        n.inputs["Material"].default_value = zone.material
        return n.outputs["Selection"]
    n = b.n("GeometryNodeInputNamedAttribute", 0, data_type="BOOLEAN")
    n.inputs["Name"].default_value = zone.attr     # face or edge attribute
    return n.outputs["Attribute"]


def _chain(b, kind, base, layers):
    """Later zones override earlier ones: value = switch(sel_k, value, v_k)."""
    out = None
    for sel, v in layers:
        sw = b.n("GeometryNodeSwitch", 1, input_type=kind)
        if out is not None:
            b.link(out, sw.inputs["False"])
        elif isinstance(base, bpy.types.NodeSocket):
            b.link(base, sw.inputs["False"])
        else:
            sw.inputs["False"].default_value = base
        sw.inputs["True"].default_value = v
        b.link(sel, sw.inputs["Switch"])
        out = sw.outputs["Output"]
    return out


def active_zones(obj):
    s = obj.subzone
    out = []
    for z in s.zones:
        if not z.enabled:
            continue
        if z.source == "MATERIAL" and z.material is None:
            continue
        if z.source in DOMAIN and not z.attr:
            continue
        out.append(z)
    return out


def face_zones(obj):
    return [z for z in active_zones(obj) if z.source != "EDGES"]


def edge_zones(obj):
    return [z for z in active_zones(obj) if z.source == "EDGES"]


def adaptive_level(obj, strength):
    """Fewer levels the harder a zone is: Hardness 0 -> full level, 1 -> none (kept)."""
    s = obj.subzone
    lvl = int(s.render_levels * (1.0 - strength) + 0.5)
    return max(min(s.adaptive_min, s.render_levels), lvl)


def _adaptive_for(obj, behavior, strength):
    s = obj.subzone
    return (s.mode == "SMOOTH_HARD" and s.adaptive and behavior == "HARD"
            and strength < KEEP_MIN)


def face_level(obj, z):
    """Render level of a face zone."""
    s = obj.subzone
    if s.mode == "PER_ZONE":
        return z.level
    if _adaptive_for(obj, z.behavior, z.strength):
        return adaptive_level(obj, z.strength)
    return s.render_levels


def base_level(obj):
    s = obj.subzone
    if _adaptive_for(obj, s.base_behavior, s.base_strength):
        return adaptive_level(obj, s.base_strength)
    return s.render_levels


def zone_levels(obj):
    """Distinct render levels in use (Per-Zone mode or adaptive hardness)."""
    lv = {base_level(obj)}
    for z in face_zones(obj):
        lv.add(face_level(obj, z))
    return sorted(lv)


def keep_layers(obj):
    """(field-less) which face zones are fully hard -> can skip subdivision."""
    return [z.behavior == "HARD" and z.strength >= KEEP_MIN for z in face_zones(obj)]


def base_keep(obj):
    s = obj.subzone
    return s.base_behavior == "HARD" and s.base_strength >= KEEP_MIN


def uses_keep(obj):
    s = obj.subzone
    return s.optimize_hard and (base_keep(obj) or any(keep_layers(obj)))


def rebuild(obj, for_apply=False):
    """(Re)generate the node tree so it matches obj.subzone. Cheap; called on every change.
    for_apply: subdivide everything but tag kept faces/original edges, so apply() can
    dissolve them into watertight n-gons (no Dissolve node exists in Geometry Nodes)."""
    s = obj.subzone
    if not s.enabled:
        mod = get_mod(obj)
        if mod is not None:
            mod.show_viewport = mod.show_render = False
        return
    mod = ensure_mod(obj)
    mod.show_viewport = mod.show_render = True
    ng = s.node_group
    if shared_elsewhere(obj, ng):        # duplicated object: give it its own tree
        ng = ng.copy()
        ng.name = f"{GROUP_PREFIX}{obj.name}"
        s.node_group = ng
        mod.node_group = ng

    ng.nodes.clear()
    ng.interface.clear()
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    b = _B(ng)
    gin = b.n("NodeGroupInput", -1)
    gout = b.n("NodeGroupOutput", 9)
    geo = gin.outputs[0]

    sel = [(z, _zone_field(b, z)) for z in face_zones(obj)]
    esel = [(z, _zone_field(b, z)) for z in edge_zones(obj)]
    base_hard = s.base_behavior == "HARD"
    base_s = s.base_strength if base_hard else 0.0

    # face fields: crease strength S, flat flag F, level L
    S = _chain(b, "FLOAT", base_s,
               [(f, z.strength if z.behavior == "HARD" else 0.0) for z, f in sel])
    flat_layers = [(f, z.behavior == "HARD" and z.flat) for z, f in sel]
    base_flat = base_hard and s.base_flat
    has_flat = base_flat or any(v for _, v in flat_layers)
    F = _chain(b, "BOOLEAN", base_flat, flat_layers) if has_flat else None

    # edge crease = mean(S) / mean(S > 0) over the faces around each edge, i.e. the
    # average strength of the hard faces touching it (0 / 0 -> 0 in Blender math)
    crease = vcrease = 0.0
    if S is not None or base_s > 0:
        if S is None:
            v = b.n("ShaderNodeValue", 2)
            v.outputs[0].default_value = base_s
            S = v.outputs[0]
        # pin S to the face domain first: zone attributes are INT and would otherwise be
        # mixed (and rounded) on edges/points before the switches see them
        fs = b.n("GeometryNodeFieldOnDomain", 2, domain="FACE", data_type="FLOAT")
        b.link(S, fs.inputs[0])
        S = fs.outputs[0]
        gt = b.n("FunctionNodeCompare", 2, data_type="FLOAT", operation="GREATER_THAN")
        b.link(S, gt.inputs["A"])
        gt.inputs["B"].default_value = 0.0
        gf = b.n("GeometryNodeFieldOnDomain", 2, domain="FACE", data_type="FLOAT")
        b.link(gt.outputs["Result"], gf.inputs[0])     # hard flag per FACE, as 0/1 float
        H = gf.outputs[0]

        def on(domain):   # mean strength of the hard faces around each edge / vertex
            e1 = b.n("GeometryNodeFieldOnDomain", 3, domain=domain, data_type="FLOAT")
            b.link(S, e1.inputs[0])
            e2 = b.n("GeometryNodeFieldOnDomain", 3, domain=domain, data_type="FLOAT")
            b.link(H, e2.inputs[0])
            div = b.n("ShaderNodeMath", 4, operation="DIVIDE")
            b.link(e1.outputs[0], div.inputs[0])
            b.link(e2.outputs[0], div.inputs[1])
            return div.outputs[0]
        crease = on("EDGE")
        # vertex crease too, so a hard zone keeps its outline corners instead of the
        # crease loop rounding them off
        vcrease = on("POINT")

    # edge zones: later ones win, Hard sets their crease, Smooth clears it
    if esel:
        out = _chain(b, "FLOAT", crease,
                     [(f, z.strength if z.behavior == "HARD" else 0.0) for z, f in esel])
        crease = out
    # pin the open ends of hard edge chains (vertex with exactly one zone edge), so the
    # chain keeps its full length instead of shrinking like a normal dart end
    pins = []
    for z, f in esel:
        if z.behavior != "HARD" or not z.pin_ends:
            continue
        # the zone attr is INT, and INT edge->point mixing rounds 1/3 down to 0: make it a
        # float on the edges first, then the edge->point step gives the true mean
        rd = b.n("GeometryNodeInputNamedAttribute", 0, data_type="FLOAT")
        rd.inputs["Name"].default_value = z.attr
        on_e = b.n("GeometryNodeFieldOnDomain", 2, domain="EDGE", data_type="FLOAT")
        b.link(rd.outputs["Attribute"], on_e.inputs[0])
        m = b.n("GeometryNodeFieldOnDomain", 3, domain="POINT", data_type="FLOAT")
        b.link(on_e.outputs[0], m.inputs[0])
        nb = b.n("GeometryNodeInputMeshVertexNeighbors", 3)
        mul = b.n("ShaderNodeMath", 4, operation="MULTIPLY")
        b.link(m.outputs[0], mul.inputs[0])
        b.link(nb.outputs["Vertex Count"], mul.inputs[1])
        eq = b.n("FunctionNodeCompare", 4, data_type="FLOAT", operation="EQUAL")
        b.link(mul.outputs[0], eq.inputs["A"])
        eq.inputs["B"].default_value = 1.0
        eq.inputs["Epsilon"].default_value = 0.01
        pins.append((eq.outputs["Result"], z.strength))
    if pins:
        vcrease = _chain(b, "FLOAT", vcrease, pins)
    # fully hard faces skip subdivision: force crease 1 on everything they touch so the
    # subdivided side is cut off along a straight line, then split them off below
    use_keep = uses_keep(obj)
    K = None
    if use_keep:
        bk = base_keep(obj)
        K = _chain(b, "BOOLEAN", bk, [(f, k) for (z, f), k in zip(sel, keep_layers(obj))])
        if K is None:                                   # only the rest of mesh is kept
            v = b.n("FunctionNodeInputBool", 2)
            v.boolean = True
            K = v.outputs[0]
        kf = b.n("GeometryNodeFieldOnDomain", 2, domain="FACE", data_type="FLOAT")
        b.link(K, kf.inputs[0])

        def touching(domain):
            m = b.n("GeometryNodeFieldOnDomain", 3, domain=domain, data_type="FLOAT")
            b.link(kf.outputs[0], m.inputs[0])
            gt0 = b.n("FunctionNodeCompare", 4, data_type="FLOAT", operation="GREATER_THAN")
            b.link(m.outputs[0], gt0.inputs["A"])
            gt0.inputs["B"].default_value = 0.0
            return gt0.outputs["Result"]
        crease = _chain(b, "FLOAT", crease, [(touching("EDGE"), 1.0)])
        vcrease = _chain(b, "FLOAT", vcrease, [(touching("POINT"), 1.0)])

    # bake creases into attributes: they must be computed on the whole mesh, before any
    # faces are separated (kept faces, per-zone levels)
    baked = []
    for val, name, dom in ((crease, CE_ATTR, "EDGE"), (vcrease, CV_ATTR, "POINT")):
        if isinstance(val, float):
            continue
        st = b.n("GeometryNodeStoreNamedAttribute", 2, data_type="FLOAT", domain=dom)
        st.inputs["Name"].default_value = name
        b.link(val, st.inputs["Value"])
        b.link(geo, st.inputs["Geometry"])
        geo = st.outputs["Geometry"]
        rd = b.n("GeometryNodeInputNamedAttribute", 4, data_type="FLOAT")
        rd.inputs["Name"].default_value = name
        if name == CE_ATTR:
            crease = rd.outputs["Attribute"]
        else:
            vcrease = rd.outputs["Attribute"]
        baked.append(name)

    sharp_layers = [(f, True) for z, f in esel if z.behavior == "HARD" and z.flat]
    if sharp_layers:
        S2 = _chain(b, "BOOLEAN", False, sharp_layers)
        st = b.n("GeometryNodeStoreNamedAttribute", 2, data_type="BOOLEAN", domain="EDGE")
        st.inputs["Name"].default_value = SHARP_ATTR
        b.link(S2, st.inputs["Value"])
        b.link(geo, st.inputs["Geometry"])
        geo = st.outputs["Geometry"]

    if has_flat:
        st = b.n("GeometryNodeStoreNamedAttribute", 2, data_type="BOOLEAN", domain="FACE")
        st.inputs["Name"].default_value = FLAT_ATTR
        if F is None:
            st.inputs["Value"].default_value = True
        else:
            b.link(F, st.inputs["Value"])
        b.link(geo, st.inputs["Geometry"])
        geo = st.outputs["Geometry"]

    kept = None
    if use_keep and for_apply:
        st = b.n("GeometryNodeStoreNamedAttribute", 2, data_type="INT", domain="FACE")
        st.inputs["Name"].default_value = KEEP_ATTR
        b.link(K, st.inputs["Value"])
        b.link(geo, st.inputs["Geometry"])
        # original face index: child faces inherit it, so apply() can tell edges inside
        # one original face (dissolve) from edges between faces (keep)
        st2 = b.n("GeometryNodeStoreNamedAttribute", 2, data_type="INT", domain="FACE")
        st2.inputs["Name"].default_value = ORIG_ATTR
        idx = b.n("GeometryNodeInputIndex", 1)
        b.link(idx.outputs[0], st2.inputs["Value"])
        b.link(st.outputs["Geometry"], st2.inputs["Geometry"])
        geo = st2.outputs["Geometry"]
    elif use_keep:
        sep = b.n("GeometryNodeSeparateGeometry", 5, domain="FACE")
        b.link(geo, sep.inputs["Geometry"])
        b.link(K, sep.inputs["Selection"])
        kept, geo = sep.outputs["Selection"], sep.outputs["Inverted"]

    isv = b.n("GeometryNodeIsViewport", 4)

    def subdiv(col, g, render_level, viewport_level=None, ec=None, vc=None, limit=None):
        sd = b.n("GeometryNodeSubdivisionSurface", col)
        b.link(g, sd.inputs["Mesh"])
        lv = b.n("GeometryNodeSwitch", col - 1, input_type="INT")
        b.link(isv.outputs[0], lv.inputs["Switch"])
        lv.inputs["False"].default_value = render_level
        lv.inputs["True"].default_value = (min(render_level, s.levels) if viewport_level is None
                                           else viewport_level)
        b.link(lv.outputs[0], sd.inputs["Level"])
        for val, name in ((crease if ec is None else ec, "Edge Crease"),
                          (vcrease if vc is None else vc, "Vertex Crease")):
            if isinstance(val, float):
                sd.inputs[name].default_value = val
            else:
                b.link(val, sd.inputs[name])
        sd.inputs["Limit Surface"].default_value = s.limit_surface if limit is None else limit
        sd.inputs["Quality"].default_value = s.quality
        try:
            sd.inputs["UV Smooth"].default_value = MENU_NAMES[s.uv_smooth]
            sd.inputs["Boundary Smooth"].default_value = MENU_NAMES[s.boundary_smooth]
        except Exception as e:  # menu item names changed: keep node defaults
            print("Sub D Zone: menu socket:", e)
        return sd.outputs["Mesh"]

    if len(zone_levels(obj)) > 1:          # Per-Zone mode or adaptive hardness
        # Staged subdivision, so borders can never open or fold:
        #   stage 1: the whole mesh to the lowest level (seamless, like a normal pass)
        #   stage k: only the faces that want more, with every point on the cut pinned
        #            (vertex crease 1) -> their border stays the exact straight polyline
        #            the coarser side already has. Semi-sharp creases carry over with the
        #            sharpness the earlier stages used up (sharpness = 10 * crease^2).
        L = _chain(b, "INT", base_level(obj), [(f, face_level(obj, z)) for z, f in sel])
        if L is None:
            v = b.n("FunctionNodeInputInt", 1)
            v.integer = base_level(obj)
            L = v.outputs[0]
        st = b.n("GeometryNodeStoreNamedAttribute", 4, data_type="INT", domain="FACE")
        st.inputs["Name"].default_value = LVL_ATTR       # child faces inherit it exactly
        b.link(L, st.inputs["Value"])
        b.link(geo, st.inputs["Geometry"])
        geo = st.outputs["Geometry"]
        baked += [LVL_ATTR, PIN_ATTR]
        lvl_rd = b.n("GeometryNodeInputNamedAttribute", 4, data_type="FLOAT")
        lvl_rd.inputs["Name"].default_value = LVL_ATTR

        levels = zone_levels(obj)
        vp = [min(l, s.levels) for l in levels]

        def used(k):            # levels already applied before stage k: render, viewport
            sw = b.n("GeometryNodeSwitch", 5, input_type="FLOAT")
            b.link(isv.outputs[0], sw.inputs["Switch"])
            sw.inputs["False"].default_value = levels[k - 1] / 10.0
            sw.inputs["True"].default_value = vp[k - 1] / 10.0
            return sw.outputs[0]

        def remaining(x, k):    # crease left after the earlier stages' levels
            if isinstance(x, float):
                return x if x >= KEEP_MIN else max(0.0, x * x - levels[k - 1] / 10.0) ** 0.5
            sq = b.n("ShaderNodeMath", 5, operation="MULTIPLY")
            b.link(x, sq.inputs[0])
            b.link(x, sq.inputs[1])
            sub = b.n("ShaderNodeMath", 5, operation="SUBTRACT")
            b.link(sq.outputs[0], sub.inputs[0])
            b.link(used(k), sub.inputs[1])
            mx = b.n("ShaderNodeMath", 5, operation="MAXIMUM")
            b.link(sub.outputs[0], mx.inputs[0])
            mx.inputs[1].default_value = 0.0
            rt = b.n("ShaderNodeMath", 5, operation="SQRT")
            b.link(mx.outputs[0], rt.inputs[0])
            full = b.n("FunctionNodeCompare", 5, data_type="FLOAT", operation="GREATER_EQUAL")
            b.link(x, full.inputs["A"])
            full.inputs["B"].default_value = KEEP_MIN
            sw = b.n("GeometryNodeSwitch", 5, input_type="FLOAT")
            b.link(full.outputs["Result"], sw.inputs["Switch"])
            b.link(rt.outputs[0], sw.inputs["False"])
            sw.inputs["True"].default_value = 1.0
            return sw.outputs[0]

        pin_rd = b.n("GeometryNodeInputNamedAttribute", 4, data_type="FLOAT")
        pin_rd.inputs["Name"].default_value = PIN_ATTR
        pin_on = b.n("FunctionNodeCompare", 5, data_type="FLOAT", operation="GREATER_THAN")
        b.link(pin_rd.outputs["Attribute"], pin_on.inputs["A"])
        pin_on.inputs["B"].default_value = 0.0

        join = b.n("GeometryNodeJoinGeometry", 7)
        last = len(levels) - 1
        cur = subdiv(6, geo, levels[0], vp[0], limit=(s.limit_surface if last == 0 else False))
        for k in range(1, len(levels)):
            # mark the cut: points touching a face that stops at a lower level
            lt = b.n("FunctionNodeCompare", 5, data_type="FLOAT", operation="LESS_THAN")
            b.link(lvl_rd.outputs["Attribute"], lt.inputs["A"])
            lt.inputs["B"].default_value = levels[k] - 0.5
            lt_f = b.n("GeometryNodeFieldOnDomain", 5, domain="FACE", data_type="FLOAT")
            b.link(lt.outputs["Result"], lt_f.inputs[0])
            on_p = b.n("GeometryNodeFieldOnDomain", 5, domain="POINT", data_type="FLOAT")
            b.link(lt_f.outputs[0], on_p.inputs[0])
            mk = b.n("GeometryNodeStoreNamedAttribute", 6, data_type="FLOAT", domain="POINT")
            mk.inputs["Name"].default_value = PIN_ATTR
            b.link(on_p.outputs[0], mk.inputs["Value"])
            b.link(cur, mk.inputs["Geometry"])
            sep = b.n("GeometryNodeSeparateGeometry", 6, domain="FACE")
            b.link(mk.outputs["Geometry"], sep.inputs["Geometry"])
            b.link(lt.outputs["Result"], sep.inputs["Selection"])
            b.link(sep.outputs["Selection"], join.inputs[0])      # done at levels[k-1]
            ec = remaining(crease, k)
            vc_layers = [(sock, remaining(st_, k)) for sock, st_ in pins]
            vc = _chain(b, "FLOAT", 0.0, [(sk, (v if isinstance(v, float) else 1.0))
                                           for sk, v in vc_layers if isinstance(v, float)])
            for sk, v in vc_layers:                                  # field strengths
                if not isinstance(v, float):
                    sw = b.n("GeometryNodeSwitch", 5, input_type="FLOAT")
                    if vc is None:
                        sw.inputs["False"].default_value = 0.0
                    else:
                        b.link(vc, sw.inputs["False"])
                    b.link(sk, sw.inputs["Switch"])
                    b.link(v, sw.inputs["True"])
                    vc = sw.outputs[0]
            vc = _chain(b, "FLOAT", 0.0 if vc is None else vc, [(pin_on.outputs["Result"], 1.0)])
            cur = subdiv(6, sep.outputs["Inverted"], levels[k] - levels[k - 1],
                         vp[k] - vp[k - 1], ec=ec, vc=vc,
                         limit=(s.limit_surface if k == last else False))
        b.link(cur, join.inputs[0])
        mrg = b.n("GeometryNodeMergeByDistance", 8)
        mrg.inputs["Distance"].default_value = MERGE_DIST
        b.link(join.outputs[0], mrg.inputs["Geometry"])
        geo = mrg.outputs["Geometry"]
    else:
        geo = subdiv(6, geo, s.render_levels)

    if kept is not None:          # put the untouched hard faces back
        join = b.n("GeometryNodeJoinGeometry", 7)
        b.link(kept, join.inputs[0])
        b.link(geo, join.inputs[0])
        mrg = b.n("GeometryNodeMergeByDistance", 8)
        mrg.inputs["Distance"].default_value = MERGE_DIST
        b.link(join.outputs[0], mrg.inputs["Geometry"])
        geo = mrg.outputs["Geometry"]

    if has_flat:
        rd = b.n("GeometryNodeInputNamedAttribute", 7, data_type="BOOLEAN")
        rd.inputs["Name"].default_value = FLAT_ATTR
        sh = b.n("GeometryNodeSetShadeSmooth", 8, domain="FACE")
        b.link(geo, sh.inputs["Mesh"])
        b.link(rd.outputs["Attribute"], sh.inputs["Selection"])
        sh.inputs["Shade Smooth"].default_value = False
        rm = b.n("GeometryNodeRemoveAttribute", 8)
        rm.inputs["Name"].default_value = FLAT_ATTR
        b.link(sh.outputs["Mesh"], rm.inputs["Geometry"])
        geo = rm.outputs["Geometry"]

    if sharp_layers:
        rd = b.n("GeometryNodeInputNamedAttribute", 7, data_type="BOOLEAN")
        rd.inputs["Name"].default_value = SHARP_ATTR
        sh = b.n("GeometryNodeSetShadeSmooth", 8, domain="EDGE")
        b.link(geo, sh.inputs["Mesh"])
        b.link(rd.outputs["Attribute"], sh.inputs["Selection"])
        sh.inputs["Shade Smooth"].default_value = False
        rm = b.n("GeometryNodeRemoveAttribute", 8)
        rm.inputs["Name"].default_value = SHARP_ATTR
        b.link(sh.outputs["Mesh"], rm.inputs["Geometry"])
        geo = rm.outputs["Geometry"]

    for name in baked:
        rm = b.n("GeometryNodeRemoveAttribute", 8)
        rm.inputs["Name"].default_value = name
        b.link(geo, rm.inputs["Geometry"])
        geo = rm.outputs["Geometry"]

    b.link(geo, gout.inputs[0])


# ------------------------------------------------------------------ rules
def classify(mat):
    """Set of {"GEM", "METAL"} from the material's shaders (looks inside node groups)."""
    found = set()
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return found

    def walk(tree, seen):
        for n in tree.nodes:
            t = n.bl_idname
            if t in ("ShaderNodeBsdfGlass", "ShaderNodeBsdfRefraction"):
                found.add("GEM")
            elif t == "ShaderNodeBsdfPrincipled":
                tr = n.inputs["Transmission Weight"]
                if tr.is_linked or tr.default_value >= 0.5:
                    found.add("GEM")
                me = n.inputs["Metallic"]
                if me.is_linked or me.default_value >= 0.5:
                    found.add("METAL")
            elif t == "ShaderNodeBsdfMetallic":
                found.add("METAL")
            elif t == "ShaderNodeGroup" and n.node_tree is not None \
                    and n.node_tree.name not in seen:
                walk(n.node_tree, seen | {n.node_tree.name})

    walk(mat.node_tree, set())
    return found


def rule_matches(rule, mat):
    if rule.match == "NAME":
        name = mat.name.lower()
        keys = [k.strip().lower() for k in rule.keywords.split(",") if k.strip()]
        return any(k in name for k in keys)
    kinds = classify(mat)
    if rule.match == "TRANSMISSIVE":
        return "GEM" in kinds
    if rule.match == "METALLIC":
        return "METAL" in kinds and "GEM" not in kinds
    return True   # ANY


RULE_KEYS = ("behavior", "strength", "flat", "level")


def apply_rules(obj, rules):
    """Make/update one material zone per material from the first matching rule.
    Zones the user made by hand are never touched. Returns (added, updated, removed)."""
    s = obj.subzone
    added = updated = removed = 0
    SUSPEND[0] += 1
    try:
        mats = []
        for sl in obj.material_slots:
            if sl.material is not None and sl.material not in mats:
                mats.append(sl.material)
        for mat in mats:
            rule = next((r for r in rules if r.enabled and rule_matches(r, mat)), None)
            zone = next((z for z in s.zones
                         if z.source == "MATERIAL" and z.material == mat), None)
            if zone is not None and not zone.from_rule:
                continue                              # hand-made: leave alone
            if rule is None:
                if zone is not None:                  # rule no longer applies
                    s.zones.remove(list(s.zones).index(zone))
                    removed += 1
                continue
            if zone is None:
                zone = s.zones.add()
                zone.source = "MATERIAL"
                zone.material = mat
                zone.name = mat.name
                zone.from_rule = True
                added += 1
            else:
                updated += 1
            for k in RULE_KEYS:
                setattr(zone, k, getattr(rule, k))
            zone.rule = rule.name
        s.index = min(s.index, len(s.zones) - 1)
    finally:
        SUSPEND[0] -= 1
    rebuild(obj)
    return added, updated, removed


# ------------------------------------------------------------------ copy
def _copy_props(src, dst, skip=()):
    for p in src.bl_rna.properties:
        k = p.identifier
        if k in ("rna_type", "name") or k in skip or p.is_readonly:
            continue
        if p.type == "COLLECTION":
            continue
        setattr(dst, k, getattr(src, k))


SETTING_SKIP = ("zones", "index", "next_id", "node_group", "replaced_mod", "replaced_state")


def copy_zones(src, dst):
    """Copy Sub D Zone settings + zones from src to dst (both in object mode).
    Material zones need the material on dst; selection/edge zones need the same
    face/edge count. Returns names of zones that were skipped."""
    a, d = src.subzone, dst.subzone
    skipped = []
    SUSPEND[0] += 1
    try:
        if d.node_group is None:
            d.enabled = True
            ensure_mod(dst)
        for z in d.zones:                      # replace what dst had
            if z.source in DOMAIN and z.attr:
                zone_attr_remove(dst, z.attr, DOMAIN[z.source])
        d.zones.clear()
        _copy_props(a, d, SETTING_SKIP)
        dmats = {sl.material for sl in dst.material_slots if sl.material}
        for z in a.zones:
            if z.source == "MATERIAL" and z.material not in dmats:
                skipped.append(z.name)
                continue
            data = None
            if z.source in DOMAIN:
                dom = DOMAIN[z.source]
                sa = src.data.attributes.get(z.attr)
                n_src = len(_mesh_elems(src.data, dom))
                if sa is None or n_src != len(_mesh_elems(dst.data, dom)):
                    skipped.append(z.name)
                    continue
                data = [v.value for v in sa.data]
            nz = d.zones.add()
            _copy_props(z, nz)
            nz.name = z.name
            if data is not None:
                d.next_id += 1
                nz.attr = f"{ATTR_PREFIX}{'e' if z.source == 'EDGES' else ''}{d.next_id}"
                at = dst.data.attributes.new(nz.attr, "INT", DOMAIN[z.source])
                at.data.foreach_set("value", data)
        d.index = min(a.index, len(d.zones) - 1)
    finally:
        SUSPEND[0] -= 1
    rebuild(dst)
    return skipped
