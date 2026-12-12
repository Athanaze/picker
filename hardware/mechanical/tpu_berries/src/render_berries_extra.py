#!/usr/bin/env python3
"""Render studio Blender Cycles previews of the 6 simulator-exact TPU Christmas-tree
harvestable raspberries:
  1. `tpu_berries_lineup.png`: 6-berry palette & size lineup across Variants 0, 1, 2
  2. `tpu_berries_cutaway_and_branch.png`: hollow interior + bottom breather + branch clip demo
  3. `tpu_berries_print_layout.png`: zero-support ZMin=0.000 print bed arrangement
  4. `tpu_berries_hooks_detail.png`: close-up comparison of R (1 pip), M (2 pips), U (3 pips) hooks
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


def setup_studio(cam_loc, target, lens=55.0, dark_bed=False):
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

    if not dark_bed:
        bpy.ops.mesh.primitive_plane_add(size=600.0, location=(0, 0, -0.05))
        floor = bpy.context.active_object
        floor.data.materials.append(make_mat("Floor", (0.24, 0.26, 0.29, 1.0), roughness=0.82))
    else:
        # Dark Textured PEI Plate stand-in (220 x 160 mm bed tray)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, -1.5))
        bed = bpy.context.active_object
        bed.scale = (200.0, 140.0, 3.0)
        bed.data.materials.append(make_mat("PEI", (0.11, 0.12, 0.13, 1.0), roughness=0.58, metallic=0.15))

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


def render_print_layout():
    clear_scene()
    setup_studio(cam_loc=(0, -170, 115), target=(0, 0, 14), lens=44.0, dark_bed=True)
    # 2 x 3 grid matching single-plate Textured PEI bed placement
    coords = [
        (-42, -22), (0, -22), (42, -22),
        (-42,  22), (0,  22), (42,  22),
    ]
    tpu_mat = make_mat("SingleSpoolRedTPU", (0.76, 0.04, 0.14, 1.0), roughness=0.46, subsurface=0.16)
    for (name, _rgba), (x, y) in zip(SPECS, coords):
        import_stl(KIT_DIR / f"{name}.stl", loc=(x, y, 0), rot=(0, 0, 0), mat=tpu_mat)
    bpy.context.scene.render.filepath = str(MEDIA_DIR / "tpu_berries_print_layout.png")
    bpy.ops.render.render(write_still=True)


def render_hooks_detail():
    clear_scene()
    setup_studio(cam_loc=(0, -92, 42), target=(0, 0, 29), lens=65.0)
    # Show R (1 pip), M (2 pips), U (3 pips) close-up side-by-side angled 22 deg so pips & throat gaps stand out!
    subset = [
        ("berry_01_ripe_v0",       (0.75, 0.04, 0.14, 1.0), -26),
        ("berry_04_mid_v0",        (0.86, 0.34, 0.24, 1.0),   0),
        ("berry_06_unripe_tug_v1", (0.36, 0.56, 0.24, 1.0),  26),
    ]
    for name, rgba, x in subset:
        mat = make_mat(f"Detail_{name}", rgba, roughness=0.44, subsurface=0.15)
        import_stl(KIT_DIR / f"{name}.stl", loc=(x, 0, 0), rot=(0, 0, -22), mat=mat)
    bpy.context.scene.render.filepath = str(MEDIA_DIR / "tpu_berries_hooks_detail.png")
    bpy.ops.render.render(write_still=True)


def main():
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    render_print_layout()
    render_hooks_detail()
    print("Rendered tpu_berries_print_layout.png and tpu_berries_hooks_detail.png")


if __name__ == "__main__":
    main()
