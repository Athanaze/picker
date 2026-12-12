#!/usr/bin/env python3
"""Render clean top-angled view of all 5 rod-holding brackets (`root -> 1 -> 2 -> 3 -> tip`)
and compose an annotated Visual Assembly & Servo Orientation Cheat-Sheet (`hyper_arm_assembly_order.webp`).
"""
from __future__ import annotations

import math
from pathlib import Path

import bpy
from mathutils import Euler, Vector

MECH_DIR = Path(__file__).resolve().parent.parent
OUT_RAW = Path("/tmp/hyper_arm_5brackets_raw.png")


def make_mat(name, rgba, rough=0.36):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = rough
    return m


def import_stl(path: Path, mat, loc=(0, 0, 0), rot_deg_world=(0, 0, 0), order="XYZ"):
    bpy.ops.wm.stl_import(filepath=str(path))
    obj = bpy.context.active_object
    obj.location = loc
    obj.rotation_mode = order
    obj.rotation_euler = Euler([math.radians(a) for a in rot_deg_world], order)
    obj.data.materials.append(mat)
    return obj


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.cycles.use_adaptive_sampling = True
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 620
    scene.view_settings.view_transform = "AgX"

    world = bpy.data.worlds.new("BG")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.04, 0.055, 0.08, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0

    bpy.ops.mesh.primitive_plane_add(size=1200, location=(0, 0, -2))
    fl = bpy.context.active_object
    fl.data.materials.append(make_mat("DarkFloor", (0.055, 0.072, 0.10, 1.0), rough=0.80))

    def add_light(loc, energy, size=180, target=(0, 0, 10)):
        bpy.ops.object.light_add(type="AREA", location=loc)
        l = bpy.context.active_object
        l.data.energy = energy
        l.data.size = size
        l.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    add_light((120, -180, 280), 650000.0, 200.0)
    add_light((-160, -120, 220), 320000.0, 220.0)
    add_light((0, 140, 200), 280000.0, 200.0)

    mat_org = make_mat("PETGOrange", (0.86, 0.28, 0.04, 1.0), rough=0.35)
    mat_ring = make_mat("PETGBright", (0.95, 0.37, 0.07, 1.0), rough=0.32)

    # All 5 parts centered cleanly inside frame: #0 Root -> #1 Ring 1 -> #2 Ring 2 -> #3 Ring 3 -> #4 Tip
    xs = [-140, -64, 0, 62, 138]
    import_stl(MECH_DIR / "cam_arm_hyper_root.stl", mat_org, loc=(xs[0], 0, 0), rot_deg_world=(0, 0, 20))
    import_stl(MECH_DIR / "cam_arm_hyper_ring_1.stl", mat_ring, loc=(xs[1], 0, 18), rot_deg_world=(0, 0, -90))
    import_stl(MECH_DIR / "cam_arm_hyper_ring_2.stl", mat_ring, loc=(xs[2], 0, 18), rot_deg_world=(0, 0, -90))
    import_stl(MECH_DIR / "cam_arm_hyper_ring_3.stl", mat_ring, loc=(xs[3], 0, 18), rot_deg_world=(0, 0, -90))
    # Print orientation already has the 3 zip-tie rod sockets facing UP (+Z) and camera deck at Z=0!
    import_stl(MECH_DIR / "cam_arm_hyper_tip.stl", mat_org, loc=(xs[4], 0, 0), rot_deg_world=(0, 0, -15))

    bpy.ops.object.camera_add(location=(0, -210, 380))
    cam = bpy.context.active_object
    scene.camera = cam
    cam.data.lens = 35.0
    cam.rotation_euler = (Vector((0, 0, 14)) - Vector((0, -210, 380))).to_track_quat("-Z", "Y").to_euler()

    scene.render.filepath = str(OUT_RAW)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
