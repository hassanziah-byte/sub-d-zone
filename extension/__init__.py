"""Sub D Zone - control subdivision by material or by a selected part of the mesh."""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       IntProperty, PointerProperty, StringProperty)
from . import core

BEHAVIOR = (("SMOOTH", "Smooth", "Subdivide and smooth these faces", "MOD_SUBSURF", 0),
            ("HARD", "Hard", "Subdivide but keep the original shape (creased edges)",
             "MESH_CUBE", 1))
MODES = (("SMOOTH_HARD", "Smooth / Hard",
          "One subdivision level for the whole object; each zone is smoothed or kept hard. "
          "Seamless: no cracks between zones", 0),
         ("PER_ZONE", "Per-Zone Levels",
          "Each zone gets its own level. Borders are snapped shut but split, so a "
          "faint shading line can show", 1))
UV_SMOOTH = (("NONE", "None", "UVs are not smoothed"),
             ("PRESERVE_CORNERS", "Keep Corners", ""),
             ("PRESERVE_CORNERS_AND_JUNCTIONS", "Keep Corners, Junctions", ""),
             ("PRESERVE_CORNERS_JUNCTIONS_AND_CONCAVE", "Keep Corners, Junctions, Concave", ""),
             ("PRESERVE_BOUNDARIES", "Keep Boundaries", "Same as the Subdivision modifier default"),
             ("SMOOTH_ALL", "All", ""))
BOUNDARY = (("PRESERVE_CORNERS", "Keep Corners", ""), ("ALL", "All", ""))


def _update(self, context):
    obj = self.id_data
    if core.SUSPEND[0]:
        return
    if isinstance(obj, bpy.types.Object) and obj.subzone.node_group is not None:
        core.rebuild(obj)


def _update_zone(self, context):
    if not core.SUSPEND[0] and self.from_rule:
        self.from_rule = False         # edited by hand: rules leave it alone from now on
    _update(self, context)


def _poll_mat(self, mat):
    obj = self.id_data
    return any(s.material == mat for s in obj.material_slots)


class SUBZONE_Zone(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", update=_update)
    source: EnumProperty(name="Source", items=(
        ("MATERIAL", "Material", "All faces using a material", "MATERIAL", 0),
        ("SELECTION", "Faces", "Faces you picked in Edit Mode", "RESTRICT_SELECT_OFF", 1),
        ("EDGES", "Edges", "Edges you picked in Edit Mode (ridges, rims, prong tips)",
         "EDGESEL", 2)))
    material: PointerProperty(type=bpy.types.Material, name="Material", poll=_poll_mat,
                              update=_update)
    attr: StringProperty(name="Attribute", description="Face attribute holding the selection")
    enabled: BoolProperty(name="Enabled", default=True, update=_update)
    behavior: EnumProperty(name="Behavior", items=BEHAVIOR, default="HARD", update=_update_zone)
    strength: FloatProperty(name="Hardness", min=0.0, max=1.0, default=1.0, subtype="FACTOR",
                            description="Crease strength. 1 keeps the shape exactly, "
                                        "lower values round the zone a little",
                            update=_update_zone)
    flat: BoolProperty(name="Flat Shading", default=True, update=_update_zone,
                       description="Shade hard faces flat (gem facets, cut edges). "
                                   "On edge zones: mark the edges sharp")
    level: IntProperty(name="Level", min=0, max=6, default=1, update=_update_zone,
                       description="Render subdivision level of this zone (Per-Zone mode)")
    pin_ends: BoolProperty(name="Pin Ends", default=True, update=_update_zone,
                           description="Keep the end points of an open edge chain in place "
                                       "(prong tips, ridges that stop). Closed loops are "
                                       "not affected")
    from_rule: BoolProperty(name="From Rule", description="Made by a rule; re-applying "
                            "rules updates it. Edit it by hand to take it over")
    rule: StringProperty(name="Rule")


class SUBZONE_Rule(bpy.types.PropertyGroup):
    name: StringProperty(name="Name")
    enabled: BoolProperty(name="Enabled", default=True)
    match: EnumProperty(name="Match", items=(
        ("NAME", "Name Contains", "Material name contains any of the keywords"),
        ("TRANSMISSIVE", "Transmissive", "Glass, crystal, gem: Transmission ≥ 0.5 or a glass shader"),
        ("METALLIC", "Metallic", "Metallic ≥ 0.5 (and not transmissive)"),
        ("ANY", "Any Material", "Every material (use last, as a fallback)")), default="NAME")
    keywords: StringProperty(name="Keywords", description="Comma separated, case ignored",
                             default="gem, diamond, crystal")
    behavior: EnumProperty(name="Behavior", items=BEHAVIOR, default="HARD")
    strength: FloatProperty(name="Hardness", min=0.0, max=1.0, default=1.0, subtype="FACTOR")
    flat: BoolProperty(name="Flat Shading", default=True)
    level: IntProperty(name="Level", min=0, max=6, default=1,
                       description="Zone level in Per-Zone mode")


class SUBZONE_SceneSettings(bpy.types.PropertyGroup):
    rules: CollectionProperty(type=SUBZONE_Rule)
    index: IntProperty(name="Active Rule")


class SUBZONE_Settings(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="Enabled", default=True, update=_update,
                          description="Turn Sub D Zone off without losing the zones")
    mode: EnumProperty(name="Mode", items=MODES, default="SMOOTH_HARD", update=_update)
    levels: IntProperty(name="Viewport", min=0, max=6, default=2, update=_update,
                        description="Viewport level (also caps zone levels in the viewport)")
    render_levels: IntProperty(name="Render", min=0, max=6, default=2, update=_update)
    base_behavior: EnumProperty(name="Rest of Mesh", items=BEHAVIOR, default="SMOOTH",
                                update=_update,
                                description="What happens to faces that are in no zone")
    base_strength: FloatProperty(name="Hardness", min=0.0, max=1.0, default=1.0,
                                 subtype="FACTOR", update=_update)
    base_flat: BoolProperty(name="Flat Shading", default=True, update=_update)
    adaptive: BoolProperty(
        name="Adaptive Levels", default=False, update=_update,
        description="Hard zones with Hardness between 0 and 1 get fewer levels the harder "
                    "they are (Hardness 0.5 at level 4 -> level 2). Fewer polygons. Borders "
                    "are snapped shut (no gaps) but split, so a faint shading line can show")
    adaptive_min: IntProperty(name="Min Level", min=0, max=6, default=1, update=_update,
                              description="Adaptive zones never go below this level")
    optimize_hard: BoolProperty(
        name="Don't Subdivide Hard Faces", default=True, update=_update,
        description="Faces in a Hard zone at full Hardness keep their original polygons "
                    "instead of being subdivided for nothing. Same shape, far fewer "
                    "polygons. Apply makes them watertight n-gons")
    quality: IntProperty(name="Quality", min=1, max=10, default=3, update=_update)
    limit_surface: BoolProperty(name="Limit Surface", default=True, update=_update)
    uv_smooth: EnumProperty(name="UV Smooth", items=UV_SMOOTH, default="PRESERVE_BOUNDARIES",
                            update=_update)
    boundary_smooth: EnumProperty(name="Boundary Smooth", items=BOUNDARY, default="ALL",
                                  update=_update)
    zones: CollectionProperty(type=SUBZONE_Zone)
    index: IntProperty(name="Active Zone")
    next_id: IntProperty()
    node_group: PointerProperty(type=bpy.types.NodeTree)
    replaced_mod: StringProperty()
    replaced_state: IntProperty()


# --------------------------------------------------------------------- operators
def _mesh_poll(context):
    o = context.active_object
    return o is not None and o.type == "MESH"


def _targets(context):
    """Selected mesh objects, active one first."""
    act = context.active_object
    objs = [o for o in context.selected_objects if o.type == "MESH" and o is not act]
    return ([act] if act is not None and act.type == "MESH" else []) + objs


def _active_zone(obj):
    s = obj.subzone
    return s.zones[s.index] if 0 <= s.index < len(s.zones) else None


class SUBZONE_OT_setup(bpy.types.Operator):
    bl_idname = "subzone.setup"
    bl_label = "Add Sub D Zone"
    bl_description = ("Add Sub D Zone to the selected objects. An existing Subdivision modifier "
                      "is switched off (not deleted) and its levels are copied")
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(lambda cls, c: _mesh_poll(c))

    def execute(self, context):
        objs = _targets(context)
        replaced = []
        for obj in objs:
            if obj.subzone.node_group is not None and core.get_mod(obj) is not None:
                continue
            obj.subzone.enabled = True
            core.ensure_mod(obj)
            core.rebuild(obj)
            if obj.subzone.replaced_mod:
                replaced.append(obj.name)
        msg = f"Sub D Zone added to {len(objs)} object(s)"
        if replaced:
            msg += f"; Subdivision switched off on {', '.join(replaced)} (levels copied)"
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class SUBZONE_OT_add_material(bpy.types.Operator):
    bl_idname = "subzone.add_material"
    bl_label = "Zone from Material"
    bl_description = "Add a zone covering every face that uses a material"
    bl_options = {"REGISTER", "UNDO"}
    bl_property = "material"

    def _items(self, context):
        o = context.active_object
        seen, out = set(), []
        for s in (o.material_slots if o else ()):
            if s.material and s.material.name not in seen:
                seen.add(s.material.name)
                out.append((s.material.name, s.material.name, ""))
        return out or [("", "(no materials)", "")]

    material: EnumProperty(name="Material", items=_items)
    poll = classmethod(lambda cls, c: _mesh_poll(c))

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        obj = context.active_object
        mat = bpy.data.materials.get(self.material)
        if mat is None:
            self.report({"WARNING"}, "This object has no materials")
            return {"CANCELLED"}
        add_zone(obj, "MATERIAL", mat.name, material=mat)
        return {"FINISHED"}


class SUBZONE_OT_add_all_materials(bpy.types.Operator):
    bl_idname = "subzone.add_all_materials"
    bl_label = "Zones for All Materials"
    bl_description = "Add one zone per material on this object (skips ones that exist)"
    bl_options = {"REGISTER", "UNDO"}
    poll = classmethod(lambda cls, c: _mesh_poll(c))

    def execute(self, context):
        obj = context.active_object
        have = {z.material for z in obj.subzone.zones if z.source == "MATERIAL"}
        n = 0
        for s in obj.material_slots:
            if s.material and s.material not in have:
                have.add(s.material)
                add_zone(obj, "MATERIAL", s.material.name, material=s.material, rebuild=False)
                n += 1
        core.rebuild(obj)
        self.report({"INFO"}, f"Added {n} zone(s)")
        return {"FINISHED"}


class SUBZONE_OT_add_selection(bpy.types.Operator):
    bl_idname = "subzone.add_selection"
    bl_label = "Zone from Selection"
    bl_description = "Add a zone from the faces (or edges) selected in Edit Mode"
    bl_options = {"REGISTER", "UNDO"}
    edges: BoolProperty(name="Edges", default=False, options={"SKIP_SAVE"},
                        description="Make an edge zone from the selected edges")

    @classmethod
    def poll(cls, context):
        return _mesh_poll(context) and context.mode == "EDIT_MESH"

    @classmethod
    def description(cls, context, props):
        return ("Add an edge zone from the selected edges: keep ridges, rims and prong tips "
                "sharp" if props.edges else "Add a zone from the faces selected in Edit Mode")

    def execute(self, context):
        obj = context.active_object
        s = obj.subzone
        s.next_id += 1
        src, dom, word = (("EDGES", "EDGE", "edge") if self.edges else
                          ("SELECTION", "FACE", "face"))
        attr = f"{core.ATTR_PREFIX}{'e' if self.edges else ''}{s.next_id}"
        n = core.zone_attr_set_selected(obj, attr, 1, dom)
        if n == 0:
            core.zone_attr_remove(obj, attr, dom)
            self.report({"WARNING"}, f"Select some {word}s first")
            return {"CANCELLED"}
        add_zone(obj, src, f"{'Edges' if self.edges else 'Faces'} {s.next_id}", attr=attr)
        self.report({"INFO"}, f"Zone made from {n} {word}(s)")
        return {"FINISHED"}


class SUBZONE_OT_assign(bpy.types.Operator):
    bl_idname = "subzone.assign"
    bl_label = "Assign"
    bl_description = "Add (or remove) the selected faces/edges to/from the active zone"
    bl_options = {"REGISTER", "UNDO"}
    remove: BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        if not (_mesh_poll(context) and context.mode == "EDIT_MESH"):
            return False
        z = _active_zone(context.active_object)
        return z is not None and z.source in core.DOMAIN

    def execute(self, context):
        obj = context.active_object
        z = _active_zone(obj)
        n = core.zone_attr_set_selected(obj, z.attr, 0 if self.remove else 1,
                                        core.DOMAIN[z.source])
        core.rebuild(obj)
        self.report({"INFO"}, f"{'Removed' if self.remove else 'Assigned'} {n} face(s)")
        return {"FINISHED"}


class SUBZONE_OT_select(bpy.types.Operator):
    bl_idname = "subzone.select"
    bl_label = "Select"
    bl_description = "Select (or deselect) the faces of the active zone"
    bl_options = {"REGISTER", "UNDO"}
    deselect: BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return (_mesh_poll(context) and context.mode == "EDIT_MESH"
                and _active_zone(context.active_object) is not None)

    def execute(self, context):
        obj = context.active_object
        core.select_zone(obj, _active_zone(obj), not self.deselect)
        return {"FINISHED"}


class SUBZONE_OT_remove_zone(bpy.types.Operator):
    bl_idname = "subzone.remove_zone"
    bl_label = "Remove Zone"
    bl_description = "Delete the active zone (the mesh is not changed)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _mesh_poll(context) and _active_zone(context.active_object) is not None

    def execute(self, context):
        obj = context.active_object
        s = obj.subzone
        z = s.zones[s.index]
        if z.source in core.DOMAIN and z.attr:
            core.zone_attr_remove(obj, z.attr, core.DOMAIN[z.source])
        s.zones.remove(s.index)
        s.index = min(s.index, len(s.zones) - 1)
        core.rebuild(obj)
        return {"FINISHED"}


class SUBZONE_OT_move_zone(bpy.types.Operator):
    bl_idname = "subzone.move_zone"
    bl_label = "Move Zone"
    bl_description = "Zones lower in the list win where they overlap"
    bl_options = {"REGISTER", "UNDO"}
    direction: EnumProperty(items=(("UP", "Up", ""), ("DOWN", "Down", "")))

    @classmethod
    def poll(cls, context):
        return _mesh_poll(context) and _active_zone(context.active_object) is not None

    def execute(self, context):
        s = context.active_object.subzone
        j = s.index + (-1 if self.direction == "UP" else 1)
        if 0 <= j < len(s.zones):
            s.zones.move(s.index, j)
            s.index = j
            core.rebuild(context.active_object)
        return {"FINISHED"}


class SUBZONE_OT_remove(bpy.types.Operator):
    bl_idname = "subzone.remove"
    bl_label = "Remove Sub D Zone"
    bl_description = ("Remove Sub D Zone and its zones. A Subdivision modifier it switched off "
                      "is switched back on")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _mesh_poll(context) and context.active_object.subzone.node_group is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        core.remove(context.active_object)
        return {"FINISHED"}


class SUBZONE_OT_apply(bpy.types.Operator):
    bl_idname = "subzone.apply"
    bl_label = "Apply Sub D Zone"
    bl_description = "Bake the subdivision into the mesh. This changes the mesh for good"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return (_mesh_poll(context) and context.mode == "OBJECT"
                and o.subzone.node_group is not None)

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Apply Sub D Zone?",
            message="The mesh is subdivided for good (Ctrl+Z still undoes it).",
            confirm_text="Apply")

    def execute(self, context):
        obj = context.active_object
        if not obj.subzone.enabled:
            self.report({"WARNING"}, "Sub D Zone is switched off; turn it on to apply")
            return {"CANCELLED"}
        core.apply(obj)
        return {"FINISHED"}


class SUBZONE_OT_copy_to_selected(bpy.types.Operator):
    bl_idname = "subzone.copy_to_selected"
    bl_label = "Copy to Selected"
    bl_description = ("Copy Sub D Zone settings and zones from the active object to the other "
                      "selected objects. Their own zones are replaced. Face/edge zones need "
                      "identical topology; material zones need the material")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return (_mesh_poll(context) and context.mode == "OBJECT"
                and o.subzone.node_group is not None and len(_targets(context)) > 1)

    def execute(self, context):
        src, *dsts = _targets(context)
        skipped = {}
        for d in dsts:
            sk = core.copy_zones(src, d)
            if sk:
                skipped[d.name] = sk
        msg = f"Copied to {len(dsts)} object(s)"
        if skipped:
            msg += "; skipped " + "; ".join(f"{k}: {', '.join(v)}" for k, v in skipped.items())
            self.report({"WARNING"}, msg)
        else:
            self.report({"INFO"}, msg)
        return {"FINISHED"}


def _rules(context):
    return context.scene.subzone_rules


DEFAULT_RULES = (
    dict(name="Gems by name", match="NAME", keywords="gem, diamond, crystal, stone, zircon, cz",
         behavior="HARD", strength=1.0, flat=True, level=1),
    dict(name="Glass / transmissive", match="TRANSMISSIVE", behavior="HARD", strength=1.0,
         flat=True, level=1),
)


class SUBZONE_OT_rules_default(bpy.types.Operator):
    bl_idname = "subzone.rules_default"
    bl_label = "Jewelry Defaults"
    bl_description = ("Add starter rules: gem names and transmissive materials Hard. "
                      "Metals need no rule: Rest of Mesh keeps them smooth")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        r = _rules(context)
        have = {x.name for x in r.rules}
        for d in DEFAULT_RULES:
            if d["name"] in have:
                continue
            x = r.rules.add()
            for k, v in d.items():
                setattr(x, k, v)
        r.index = len(r.rules) - 1
        return {"FINISHED"}


class SUBZONE_OT_rule_add(bpy.types.Operator):
    bl_idname = "subzone.rule_add"
    bl_label = "Add Rule"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        r = _rules(context)
        x = r.rules.add()
        x.name = f"Rule {len(r.rules)}"
        r.index = len(r.rules) - 1
        return {"FINISHED"}


class SUBZONE_OT_rule_remove(bpy.types.Operator):
    bl_idname = "subzone.rule_remove"
    bl_label = "Remove Rule"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        r = context.scene.subzone_rules
        return 0 <= r.index < len(r.rules)

    def execute(self, context):
        r = _rules(context)
        r.rules.remove(r.index)
        r.index = min(r.index, len(r.rules) - 1)
        return {"FINISHED"}


class SUBZONE_OT_rule_move(bpy.types.Operator):
    bl_idname = "subzone.rule_move"
    bl_label = "Move Rule"
    bl_description = "The first matching rule wins"
    bl_options = {"REGISTER", "UNDO"}
    direction: EnumProperty(items=(("UP", "Up", ""), ("DOWN", "Down", "")))

    @classmethod
    def poll(cls, context):
        r = context.scene.subzone_rules
        return 0 <= r.index < len(r.rules)

    def execute(self, context):
        r = _rules(context)
        j = r.index + (-1 if self.direction == "UP" else 1)
        if 0 <= j < len(r.rules):
            r.rules.move(r.index, j)
            r.index = j
        return {"FINISHED"}


class SUBZONE_OT_apply_rules(bpy.types.Operator):
    bl_idname = "subzone.apply_rules"
    bl_label = "Apply Rules to Selected"
    bl_description = ("Give every selected object one zone per matching material (adds Sub D Zone "
                      "where missing). Zones you made or edited by hand are left alone")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _mesh_poll(context) and len(context.scene.subzone_rules.rules) > 0

    def execute(self, context):
        rules = _rules(context).rules
        tot = [0, 0, 0]
        objs = _targets(context)
        for obj in objs:
            if obj.subzone.node_group is None or core.get_mod(obj) is None:
                obj.subzone.enabled = True
                core.ensure_mod(obj)
            for i, n in enumerate(core.apply_rules(obj, rules)):
                tot[i] += n
        self.report({"INFO"}, f"{len(objs)} object(s): {tot[0]} zone(s) added, "
                              f"{tot[1]} updated, {tot[2]} removed")
        return {"FINISHED"}


def add_zone(obj, source, name, material=None, attr="", rebuild=True):
    s = obj.subzone
    z = s.zones.add()
    z.source = source
    z.attr = attr
    z.name = name
    if material is not None:
        z.material = material
    z.level = max(0, s.render_levels - 1)
    if source == "EDGES":
        z.behavior = "HARD"
    s.index = len(s.zones) - 1
    if rebuild:
        core.rebuild(obj)
    return z


# --------------------------------------------------------------------- UI
class SUBZONE_UL_zones(bpy.types.UIList):
    def draw_item(self, context, layout, data, z, icon, active_data, active_prop, index):
        row = layout.row(align=True)
        row.prop(z, "enabled", text="")
        row.prop(z, "name", text="", emboss=False, icon={
            "MATERIAL": "MATERIAL", "SELECTION": "FACESEL", "EDGES": "EDGESEL"}[z.source])
        if z.from_rule:
            row.label(text="", icon="SORTALPHA")
        if z.source != "EDGES" and (data.mode == "PER_ZONE" or data.adaptive):
            row.label(text=f"L{core.face_level(data.id_data, z)}")
        row.label(text="", icon="MOD_SUBSURF" if z.behavior == "SMOOTH" else "MESH_CUBE")


class SUBZONE_PT_main(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Sub D Zone"
    bl_label = "Sub D Zone"

    @classmethod
    def poll(cls, context):
        return _mesh_poll(context)

    def draw_header(self, context):
        s = context.active_object.subzone
        if s.node_group is not None:
            self.layout.prop(s, "enabled", text="")

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        s = obj.subzone
        if s.node_group is None or core.get_mod(obj) is None:
            n = len(_targets(context))
            layout.operator("subzone.setup", icon="MOD_SUBSURF",
                            text="Add Sub D Zone" if n < 2 else f"Add Sub D Zone to {n} Objects")
            if any(m.type == "SUBSURF" for m in obj.modifiers):
                layout.label(text="Existing Subdivision will be switched off", icon="INFO")
            layout.label(text="Or use Rules below for one-click setup", icon="SORTALPHA")
            return
        layout.active = s.enabled

        layout.prop(s, "mode", text="")
        col = layout.column(align=True)
        col.prop(s, "levels")
        col.prop(s, "render_levels")
        if s.mode == "SMOOTH_HARD":
            r = layout.row(align=True)
            r.prop(s, "adaptive", toggle=True, icon="MOD_DECIM")
            if s.adaptive:
                r.prop(s, "adaptive_min")
                if len(core.zone_levels(obj)) > 1:
                    layout.label(text="Adaptive borders: closed, faint shading line", icon="INFO")
        if s.mode == "PER_ZONE":
            box = layout.box()
            box.label(text="Zone borders are closed but split", icon="INFO")
            box.label(text="(T-junctions): a faint shading line")
            box.label(text="can show. Smooth / Hard is fully joined.")
            box.label(text="Viewport level caps each zone's level.")

        layout.label(text="Zones (lower ones win):")
        row = layout.row()
        row.template_list("SUBZONE_UL_zones", "", s, "zones", s, "index", rows=4)
        side = row.column(align=True)
        side.operator("subzone.add_material", text="", icon="MATERIAL")
        side.operator("subzone.add_selection", text="", icon="FACESEL")
        side.operator("subzone.add_selection", text="", icon="EDGESEL").edges = True
        side.operator("subzone.remove_zone", text="", icon="REMOVE")
        side.separator()
        side.operator("subzone.move_zone", text="", icon="TRIA_UP").direction = "UP"
        side.operator("subzone.move_zone", text="", icon="TRIA_DOWN").direction = "DOWN"

        r = layout.row(align=True)
        r.operator("subzone.add_all_materials", icon="MATERIAL_DATA")
        if context.mode == "EDIT_MESH":
            r = layout.row(align=True)
            r.operator("subzone.add_selection", text="From Faces", icon="FACESEL")
            r.operator("subzone.add_selection", text="From Edges", icon="EDGESEL").edges = True
        else:
            layout.label(text="Edit Mode: zones from faces/edges", icon="EDITMODE_HLT")
            if len(_targets(context)) > 1:
                layout.operator("subzone.copy_to_selected", icon="PASTEDOWN")

        z = _active_zone(obj)
        if z is not None:
            box = layout.box()
            if z.source == "MATERIAL":
                box.prop(z, "material")
            if z.from_rule:
                box.label(text=f"From rule: {z.rule}  (edit to take over)", icon="SORTALPHA")
            box.row().prop(z, "behavior", expand=True)
            if z.behavior == "HARD":
                box.prop(z, "strength")
                box.prop(z, "flat", text="Sharp Shading" if z.source == "EDGES"
                         else "Flat Shading")
                if z.source == "EDGES":
                    box.prop(z, "pin_ends")
            if s.mode == "PER_ZONE" and z.source != "EDGES":
                box.prop(z, "level")
            elif z.source != "EDGES" and z.behavior == "HARD":
                if z.strength >= core.KEEP_MIN and s.optimize_hard:
                    box.label(text="Not subdivided (full hardness)", icon="CHECKMARK")
                elif s.adaptive:
                    box.label(text=f"Adaptive: level {core.face_level(obj, z)} "
                                   f"of {s.render_levels}", icon="MOD_DECIM")
            if context.mode == "EDIT_MESH":
                r = box.row(align=True)
                if z.source in core.DOMAIN:
                    r.operator("subzone.assign", text="Assign")
                    r.operator("subzone.assign", text="Remove").remove = True
                r.operator("subzone.select", text="Select")
                r.operator("subzone.select", text="Deselect").deselect = True


class SUBZONE_PT_rest(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Sub D Zone"
    bl_label = "Rest of Mesh"
    bl_parent_id = "SUBZONE_PT_main"

    @classmethod
    def poll(cls, context):
        return _mesh_poll(context) and context.active_object.subzone.node_group is not None

    def draw(self, context):
        s = context.active_object.subzone
        layout = self.layout
        layout.active = s.enabled
        layout.row().prop(s, "base_behavior", expand=True)
        if s.base_behavior == "HARD":
            layout.prop(s, "base_strength")
            layout.prop(s, "base_flat")


class SUBZONE_PT_advanced(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Sub D Zone"
    bl_label = "Advanced"
    bl_parent_id = "SUBZONE_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    poll = SUBZONE_PT_rest.poll

    def draw(self, context):
        s = context.active_object.subzone
        layout = self.layout
        layout.active = s.enabled
        layout.prop(s, "optimize_hard")
        layout.prop(s, "quality")
        layout.prop(s, "limit_surface")
        layout.prop(s, "uv_smooth")
        layout.prop(s, "boundary_smooth")
        layout.separator()
        r = layout.row(align=True)
        r.operator("subzone.apply", icon="CHECKMARK")
        r.operator("subzone.remove", icon="TRASH")


class SUBZONE_UL_rules(bpy.types.UIList):
    def draw_item(self, context, layout, data, r, icon, active_data, active_prop, index):
        row = layout.row(align=True)
        row.prop(r, "enabled", text="")
        row.prop(r, "name", text="", emboss=False)
        row.label(text="", icon="MOD_SUBSURF" if r.behavior == "SMOOTH" else "MESH_CUBE")


class SUBZONE_PT_rules(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Sub D Zone"
    bl_label = "Rules"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        rs = context.scene.subzone_rules
        layout.label(text="Material → zone (first match wins):")
        row = layout.row()
        row.template_list("SUBZONE_UL_rules", "", rs, "rules", rs, "index", rows=3)
        side = row.column(align=True)
        side.operator("subzone.rule_add", text="", icon="ADD")
        side.operator("subzone.rule_remove", text="", icon="REMOVE")
        side.separator()
        side.operator("subzone.rule_move", text="", icon="TRIA_UP").direction = "UP"
        side.operator("subzone.rule_move", text="", icon="TRIA_DOWN").direction = "DOWN"
        if not rs.rules:
            layout.operator("subzone.rules_default", icon="PRESET")
        if 0 <= rs.index < len(rs.rules):
            r = rs.rules[rs.index]
            box = layout.box()
            box.prop(r, "match", text="")
            if r.match == "NAME":
                box.prop(r, "keywords", text="")
            box.row().prop(r, "behavior", expand=True)
            if r.behavior == "HARD":
                box.prop(r, "strength")
                box.prop(r, "flat")
            box.prop(r, "level", text="Level (Per-Zone mode)")
        n = len(_targets(context))
        layout.operator("subzone.apply_rules", icon="CHECKMARK",
                        text=f"Apply Rules to {n} Object{'s' if n != 1 else ''}")


classes = (SUBZONE_Zone, SUBZONE_Rule, SUBZONE_SceneSettings, SUBZONE_Settings,
           SUBZONE_OT_setup, SUBZONE_OT_add_material, SUBZONE_OT_add_all_materials,
           SUBZONE_OT_add_selection, SUBZONE_OT_assign, SUBZONE_OT_select,
           SUBZONE_OT_remove_zone, SUBZONE_OT_move_zone, SUBZONE_OT_remove, SUBZONE_OT_apply,
           SUBZONE_OT_copy_to_selected, SUBZONE_OT_rules_default, SUBZONE_OT_rule_add,
           SUBZONE_OT_rule_remove, SUBZONE_OT_rule_move, SUBZONE_OT_apply_rules,
           SUBZONE_UL_zones, SUBZONE_UL_rules, SUBZONE_PT_main, SUBZONE_PT_rest,
           SUBZONE_PT_advanced, SUBZONE_PT_rules)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.subzone = PointerProperty(type=SUBZONE_Settings)
    bpy.types.Scene.subzone_rules = PointerProperty(type=SUBZONE_SceneSettings)


def unregister():
    del bpy.types.Scene.subzone_rules
    del bpy.types.Object.subzone
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
