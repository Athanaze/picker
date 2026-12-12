#!/usr/bin/env python3
"""Render studio Blender Cycles previews (lineup, cross-section cutaway, and Christmas-tree branch demo)
of the 6 simulator-exact TPU Christmas-tree harvestable raspberries.
"""
from __future__ import annotations

import math
from pathlib import Path

import bpy
from mathutils import Vector

SRC_DIR = Path(__file__).resolve().parent
KIT_DIR = SRC_DIR.parent
MEDIA_DIR = KIT_DIR / "media"

SPECS = [
    ("berry_01_ripe_v0",       (0.75, 0.04, 0.14, 1.0)),  # Crimson ripe
    ("berry_02_ripe_v1",       (0.68, 0.03, 0.12, 1.0)),  # Deep ruby ripe
    ("berry_03_hero_xl_v2",    (0.82, 0.05, 0.16, 1.0)),  # Bright ruby XL hero
    ("berry_04_mid_v0",        (0.86, 0.34, 0.24, 1.0)),  # Coral mid-ripe
    ("berry_05_mid_v2",        (0.82, 0.26, 0.20, 1.0)),  # Peach-crimson mid
    ("berry_06_unripe_tug_v1", (0.36, 0.56, 0.24, 1.0)),  # Sage green unripe tug
]


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_mat(name, rgba, roughness=0.48, metallic=0.0, subsurface=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if subsurface > 0 and "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = subsurface
    return mat


def setup_studio(cam_loc, target, ortho_scale=None, lens=55.0):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.cycles.use_adaptive_sampling = True
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1100
    scene.view_settings.view_transform = "AgX"

    world = bpy.data.worlds.new("Studio")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.14, 0.15, 0.17, 1.0)
    bg.inputs["Strength"].default_value = 0.85

    # Matte light-grey floor
    bpy.ops.mesh.primitive_plane_add(size=600.0, location=(0, 0, -0.05))
    floor = bpy.context.active_object
    floor.data.materials.append(make_mat("Floor", (0.24, 0.26, 0.29, 1.0), roughness=0.82))

    # Key, fill, rim area lights
    def add_light(name, loc, energy, size=140.0, look=(0, 0, 15)):
        bpy.ops.object.light_add(type="AREA", location=loc)
        l = bpy.context.active_object
        l.name = name
        l.data.energy = energy
        l.data.size = size
        direction = Vector(look) - Vector(loc)
        l.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    add_light("Key", (90, -110, 140), 260000.0, 120.0)
    add_light("Fill", (-110, -70, 90), 95000.0, 160.0)
    add_light("Rim", (0, 110, 110), 140000.0, 120.0)

    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    scene.camera = cam
    if ortho_scale is not None:
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = ortho_scale
    else:
        cam.data.lens = lens
    cam.data.clip_end = 2000.0
    direction = Vector(target) - Vector(cam_loc)
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def import_stl(path: Path, loc=(0, 0, 0), rot=(0, 0, 0), mat=None):
    bpy.ops.wm.stl_import(filepath=str(path))
    obj = bpy.context.active_object
    obj.location = loc
    obj.rotation_euler = [math.radians(a) for a in rot]
    if mat:
        obj.data.materials.append(mat)
    return obj


def render_lineup():
    clear_scene()
    setup_studio(cam_loc=(0, -215, 75), target=(0, 0, 17), lens=46.0)
    xs = [-78, -47, -16, 16, 47, 78]
    for (name, rgba), x in zip(SPECS, xs):
        mat = make_mat(f"Mat_{name}", rgba, roughness=0.50, subsurface=0.18)
        import_stl(KIT_DIR / f"{name}.stl", loc=(x, 0, 0), rot=(0, 0, -20), mat=mat)
    bpy.context.scene.render.filepath = str(MEDIA_DIR / "tpu_berries_lineup.png")
    bpy.ops.render.render(write_still=True)


def render_cutaway_and_branch():
    clear_scene()
    setup_studio(cam_loc=(0, -110, 38), target=(0, 0, 21), lens=55.0)

    # Left: Cross-section of Hero Berry showing hollow simulator interior + wishbone hook
    mat_red = make_mat("BerryCut", (0.78, 0.05, 0.14, 1.0), roughness=0.48, subsurface=0.15)
    berry_l = import_stl(KIT_DIR / "berry_03_hero_xl_v2.stl", loc=(-26, 0, 0), mat=mat_red)
    bpy.ops.mesh.primitive_cube_add(size=80, location=(-26, -40, 25))
    cutter = bpy.context.active_object
    mod = berry_l.modifiers.new("HalfCut", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = cutter
    bpy.context.view_layer.objects.active = berry_l
    bpy.ops.object.modifier_apply(modifier="HalfCut")
    bpy.data.objects.remove(cutter, do_unlink=True)

    # Right: Ripe berry + Mid berry clipped onto a mock 3.0 mm Christmas tree branch rod!
    mat_twig = make_mat("TwigWire", (0.14, 0.34, 0.14, 1.0), roughness=0.55)
    bpy.ops.mesh.primitive_cylinder_add(radius=1.6, depth=75, location=(28, 0, 32), rotation=(0, math.radians(90), 0))
    twig = bpy.context.active_object
    twig.data.materials.append(mat_twig)

    mat_r = make_mat("BerryR", (0.75, 0.04, 0.14, 1.0), roughness=0.48, subsurface=0.15)
    # Place ripe berry so its branch pocket (Z ~ 31.5) sits right around the Z=32 twig!
    import_stl(KIT_DIR / "berry_01_ripe_v0.stl", loc=(16, 0, 0.5), mat=mat_r)
    mat_m = make_mat("BerryM", (0.86, 0.34, 0.24, 1.0), roughness=0.48, subsurface=0.15)
    import_stl(KIT_DIR / "berry_04_mid_v0.stl", loc=(40, 0, 1.2), mat=mat_m)

    bpy.context.scene.render.filepath = str(MEDIA_DIR / "tpu_berries_cutaway_and_branch.png")
    bpy.ops.render.render(write_still=True)


def main():
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    render_lineup()
    render_cutaway_and_branch()
    print("Rendered tpu_berries_lineup.png and tpu_berries_cutaway_and_branch.png")


if __name__ == "__main__":
    main()
