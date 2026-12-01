# SPDX-License-Identifier: MIT
"""Decimate an STL to about N triangles with Blender's "collapse" decimator, write a binary STL.

  blender -b --factory-startup -P decimate_stl.py -- IN.stl OUT.stl N

Used by render_board.sh for docs/media/board/board.stl (GitHub shows STL files in a 3D viewer;
the full KiCad export is too heavy for it). Units and coordinates are kept (mm, board frame).
"""
import sys

import bpy

src, dst, target = sys.argv[sys.argv.index("--") + 1:][:3]
target = int(target)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.stl_import(filepath=src)
objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
total = sum(len(o.data.polygons) for o in objs)
print(f"input faces: {total}")
for o in objs:
    # merge the duplicate vertices of the STL soup first, so the decimator sees connected surfaces
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=0.0005)
    bpy.ops.object.mode_set(mode="OBJECT")
merged = sum(len(o.data.polygons) for o in objs)
ratio = min(1.0, target / max(1, merged))
for o in objs:
    m = o.modifiers.new("dec", "DECIMATE")
    m.decimate_type = "COLLAPSE"
    m.ratio = ratio
    m.use_collapse_triangulate = True
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=m.name)
out = sum(len(o.data.polygons) for o in objs)
print(f"output faces: {out} (ratio {ratio:.3f})")
bpy.ops.object.select_all(action="SELECT")
bpy.ops.wm.stl_export(filepath=dst, ascii_format=False, export_selected_objects=True, apply_modifiers=True,
                      global_scale=1.0, forward_axis="Y", up_axis="Z")
