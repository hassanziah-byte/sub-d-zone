# Sub D Zone

Control subdivision by **material** or by a **selected part of the mesh**: smooth the metal, keep the gem facets sharp, all on one object and without applying anything.

Requires Blender 5.3+.

## Install
**Drag this link into any Blender 5.3+ window:**

[![Drag into Blender to install](https://img.shields.io/badge/Drag%20into%20Blender-Install%20Sub%20D%20Zone%200.4.2%20alpha-E87D0D?style=for-the-badge&logo=blender&logoColor=white)](https://github.com/hassanziah-byte/sub-d-zone/releases/download/v0.4.2-alpha/subzone-0.4.2-alpha.zip?repository=https%3A%2F%2Fgithub.com%2Fhassanziah-byte%2Fsub-d-zone%2Freleases%2Flatest%2Fdownload%2Findex.json&blender_version_min=5.3.0)

> **First install: drag & drop twice.** The first drop asks to add the Sub D Zone repository (and to allow online access if it's off); accept it. Drag the link in again and click **Install**. After that, Blender shows updates for Sub D Zone like any other extension.
>
> Drag the button itself into Blender. Clicking it just downloads the zip, which you can then install manually (below).

Or download `subzone-<version>.zip` from
[Releases](https://github.com/hassanziah-byte/sub-d-zone/releases) and use
*Edit › Preferences › Get Extensions › Install from Disk*.

## How it works
- **Zones**: each zone is a material, a set of faces you picked in Edit Mode, or a set of edges (ridges, rims, prong tips). Face and edge picks are saved on the mesh as attributes.
- **Non-destructive**: zones drive one Geometry Nodes modifier, `Sub D Zone`, which is rebuilt live whenever you change a setting.
- **Overlap**: where zones overlap, the zone lower in the list wins.

## Modes
| Mode | What it does | Trade-off |
|---|---|---|
| **Smooth / Hard** (default) | One subdivision level; each zone is smoothed or kept hard (creased edges + corners, optional flat shading). | Seamless mesh, no cracks. Safe for GLB export. |
| **Per-Zone Levels** | Every zone gets its own level. | Subdivided in stages: the whole mesh to the lowest level first, then only the finer zones further with their border pinned. Borders are closed by construction (no gaps, no folds) but not welded, so a faint shading line can show. |
| **Adaptive Levels** (Smooth / Hard option) | Hard zones with Hardness between 0 and 1 get fewer levels the harder they are (0.5 at level 4 → level 2), never below *Min Level*. | Same as Per-Zone: closed, split borders. |

## Hard faces stay light
Faces in a Hard zone at **Hardness 1** are not subdivided at all (Advanced → *Don't Subdivide Hard Faces*, on by default). The shape is identical, because a fully sharp crease already cuts the subdivision into independent sides, but a faceted gem keeps its original polygon count instead of multiplying it by 4 per level. Live, the border has collinear T-junctions; they are invisible because the points lie exactly on the straight hard edge. **Apply** turns each hard face into one watertight n-gon that includes the border points. A Hardness below 1 has to round, so it is still subdivided.

## Rules (one click for a whole product line)
Open the **Rules** panel and click **Jewelry Defaults** (gem names and transmissive materials → Hard; metals need no rule, Rest of Mesh keeps them smooth), or write your own rules: match by material name keywords, transmissive, metallic, or any material. The first matching rule wins. **Apply Rules to Selected** adds Sub D Zone where it's missing and makes one zone per matching material. Re-applying updates rule-made zones; a zone you edit by hand is taken over and left alone from then on.

## Edge zones
In Edit Mode, select edges and click **From Edges**. Hard edges are creased and shaded sharp. **Pin Ends** keeps the end points of an open chain in place, so a single ridge or a prong tip keeps its full length. Closed loops such as a bezel rim stay smooth curves.

## Several objects
**Add Sub D Zone** and **Apply Rules** work on every selected object. **Copy to Selected** copies settings and zones from the active object. Material zones need the material on the target; face and edge zones need identical topology.

## Use
Find Sub D Zone in the 3D Viewport sidebar (N) under the **Sub D Zone** tab:
1. **Add Sub D Zone**. If the object already has a Subdivision modifier, it is switched off (not deleted) and its levels are copied.
2. Add zones: **Zone from Material** or **Zones for All Materials**, or Tab into Edit Mode and click **From Faces** or **From Edges**. In Edit Mode you can also **Assign**, **Remove** and **Select** for the active zone.
3. Set each zone to **Smooth** or **Hard**. For Hard zones, **Hardness** below 1 rounds the edges slightly.
4. **Rest of Mesh** sets what happens to faces that are in no zone.
5. Under **Advanced**: **Apply** bakes the result into the mesh, and **Remove** deletes Sub D Zone and switches any replaced Subdivision modifier back on.

## Test
```
BLENDER_EXE=".../blender.exe" ./run_blender.sh tests/verify_subzone.py
```

Requires Blender 5.3+. GPL-3.0-or-later.
