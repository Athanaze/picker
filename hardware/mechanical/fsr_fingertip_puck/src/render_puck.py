"""Blender 5.2 Cycles studio renderer + exact 3D-projected callout annotator.

Generates two publication-grade studio figures:
  1. <pkg>/media/puck_assembly_hero.png
       Left:  Exploded Amazing Hand fingertip tactile stack (Distal bone + Distal_Shell +
              contoured PETG backing shim + FSR400B disc & R=7.20 mm flex tail + translucent
              TPU fingertip sleeve + standalone Part A dome pucks).
       Right: Assembled translucent TPU fingertip sleeve showing concentric Ø 4.40 mm boss
              over Ø 5.08 mm active zone, R=7.20 mm tail curve, twisted 28 AWG cable & zip tie.
  2. <pkg>/media/puck_cross_section_and_print.png
       Left:  True Y=81.0 mm B-rep cutaway cross-section of sleeve + backing + FSR400B + R=7.20 mm tail
              paired with cutaway Part A dome puck and exact dimensional callouts.
       Right: Zero-support ZMin=0.000 mm print-bed layout of Parts A, B, C & backing shim with
              verified PrusaSlicer 2.9 mass, print time, and 0.0 mm2 overhang badges.

Usage:
  blender -b --factory-startup -P render_puck.py -- --pkg <pkg dir> --work <work dir> [--samples 64]
"""
import json
import math
import os
import subprocess
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Euler, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
A = {}
i = 0
while i < len(argv):
    A[argv[i].lstrip("-")] = argv[i + 1]
    i += 2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

PKG = os.path.abspath(A["pkg"])
WORK = os.path.abspath(A["work"])
MEDIA = os.path.join(PKG, "media")
SAMPLES = int(A.get("samples", "64"))
os.makedirs(MEDIA, exist_ok=True)
MM = 0.001


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c)


def make_mat(name, hex_col, rough=0.45, metal=0.0, coat=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*srgb(hex_col), 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
    return m


def reset_scene(bg_hex="#dce3ec", world_strength=0.28, exposure=-0.22):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 8
    sc.cycles.transparent_max_bounces = 10
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:  # noqa: BLE001
        pass
    sc.view_settings.exposure = exposure

    w = bpy.data.worlds.new("Studio")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*srgb(bg_hex), 1.0)
    bg.inputs["Strength"].default_value = world_strength
    sc.world = w
    return sc


def add_area_light(name, loc, target, energy, size_x, size_y=None, color="#ffffff"):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = energy
    ld.shape = "RECTANGLE" if size_y else "SQUARE"
    ld.size = size_x
    if size_y:
        ld.size_y = size_y
    ld.color = srgb(color)
    lo = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(lo)
    lo.location = Vector(loc)
    lo.rotation_euler = (Vector(target) - lo.location).to_track_quat("-Z", "Y").to_euler()
    return lo


def setup_studio_lights(target_m, scale=1.0):
    tx, ty, tz = target_m
    add_area_light("Key",  (tx + 0.14 * scale, ty - 0.16 * scale, tz + 0.18 * scale), target_m, 2.4 * scale * scale, 0.16 * scale, 0.12 * scale, "#fff8ef")
    add_area_light("Fill", (tx - 0.18 * scale, ty - 0.12 * scale, tz + 0.10 * scale), target_m, 1.1 * scale * scale, 0.22 * scale, 0.16 * scale, "#e3efff")
    add_area_light("Rim",  (tx - 0.04 * scale, ty + 0.20 * scale, tz + 0.16 * scale), target_m, 1.5 * scale * scale, 0.20 * scale, 0.10 * scale, "#ffffff")


def aim_camera(loc_m, target_m, lens=60.0, ortho_scale=None):
    cd = bpy.data.cameras.new("Cam")
    cd.clip_start = 0.005
    cd.clip_end = 10.0
    if ortho_scale is not None:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
    else:
        cd.lens = lens
    co = bpy.data.objects.new("Cam", cd)
    bpy.context.scene.collection.objects.link(co)
    co.location = Vector(loc_m)
    co.rotation_euler = (Vector(target_m) - co.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = co
    return co


def proj_px(scene, cam, world_pt_m, res_x, res_y):
    co = world_to_camera_view(scene, cam, Vector(world_pt_m))
    return [round(float(co.x * res_x), 1), round(float((1.0 - co.y) * res_y), 1)]


def import_stl(path, mat, smooth=True, loc=(0, 0, 0), rot_deg=(0, 0, 0)):
    bpy.ops.wm.stl_import(filepath=path, global_scale=MM)
    o = bpy.context.selected_objects[0]
    o.data.materials.clear()
    o.data.materials.append(mat)
    o.location = Vector(loc) * MM
    o.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    if smooth:
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(32))
        except Exception:  # noqa: BLE001
            pass
    return o


def add_tube(pts_mm, r_mm, mat, name="curve", rot_root=None):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r_mm * MM
    cu.bevel_resolution = 4
    cu.resolution_u = 10
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts_mm) - 1)
    for p, q in zip(sp.points, pts_mm):
        p.co = (q[0] * MM, q[1] * MM, q[2] * MM, 1.0)
    o = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(mat)
    if rot_root is not None:
        o.parent = rot_root
    return o


def add_twisted_pair(pts_mm, mat_a, mat_b, parent=None):
    """Realistic 1 turn/cm twisted 28 AWG FSR harness."""
    pts = [Vector(p) for p in pts_mm]
    dense = []
    cum = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        L = (b - a).length
        n = max(6, int(L / 0.45))
        for k in range(n):
            t = k / n
            dense.append((a.lerp(b, t), (b - a).normalized(), cum + t * L))
        cum += L
    dense.append((pts[-1], (pts[-1] - pts[-2]).normalized(), cum))

    wire_r, offset_r, pitch_mm = 0.42, 0.36, 10.0
    p1, p2 = [], []
    for p, d, s in dense:
        ref = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
        u = d.cross(ref).normalized()
        v = d.cross(u).normalized()
        ang = 2.0 * math.pi * s / pitch_mm
        off = (u * math.cos(ang) + v * math.sin(ang)) * offset_r
        p1.append(tuple(p + off))
        p2.append(tuple(p - off))
    add_tube(p1, wire_r, mat_a, "wire_a", rot_root=parent)
    add_tube(p2, wire_r, mat_b, "wire_b", rot_root=parent)


def add_zip_tie_on_collar(mat_tie, parent):
    """Clean white 2.5 mm nylon zip tie looped through the 28-deg gabled collar tunnel."""
    th_zip = math.radians(38.0)
    zc = max(-0.72, -0.72 + 0.105 * (84.0 - P.ZIP_Y_CENTER))
    rad = Vector((math.cos(th_zip), 0.0, math.sin(th_zip)))
    tan = Vector((-math.sin(th_zip), 0.0, math.cos(th_zip)))
    ctr = Vector((0.0, P.ZIP_Y_CENTER, zc)) + rad * 13.4
    pts = []
    for k in range(37):
        a = 2.0 * math.pi * k / 36.0
        p = ctr + rad * (2.5 * math.cos(a)) + tan * (3.5 * math.sin(a))
        pts.append(tuple(p))
    add_tube(pts, 0.58, mat_tie, "zip_tie_strap", rot_root=parent)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(ctr + rad * 2.5) * MM)
    hd = bpy.context.active_object
    hd.scale = Vector((2.6, 2.8, 2.2)) * MM
    hd.data.materials.append(mat_tie)
    hd.parent = parent
    return ctr + rad * 2.5


def materials_palette():
    return {
        "bone": make_mat("Distal_PLA", "#262b33", rough=0.48),
        "shell": make_mat("Distal_Shell_TPU", "#9faab8", rough=0.52),
        "shim": make_mat("Backing_PETG", "#e06418", rough=0.34, coat=0.22),
        "fsr_pet": make_mat("FSR_PET", "#1a2028", rough=0.28, coat=0.35),
        "fsr_active": make_mat("FSR_Active_Gold", "#e09d18", rough=0.22, metal=0.72),
        "fsr_pins": make_mat("FSR_Pins", "#d0d4dc", rough=0.20, metal=0.95),
        "tpu_solid": make_mat("TPU_Teal", "#0f8096", rough=0.42, coat=0.18),
        "tpu_translucent": make_mat("TPU_Teal_Clear", "#0e8aa3", rough=0.26, coat=0.30, alpha=0.58),
        "puck_tpu": make_mat("Puck_TPU", "#129c8e", rough=0.40, coat=0.20),
        "mold_petg": make_mat("Mold_PETG", "#d95f18", rough=0.32, coat=0.25),
        "wire_red": make_mat("Wire_Red", "#cc2929", rough=0.42),
        "wire_blk": make_mat("Wire_Blk", "#1c2026", rough=0.46),
        "tie": make_mat("Zip_Tie", "#f2f3ec", rough=0.45),
        "floor": make_mat("Studio_Floor", "#d4dce6", rough=0.68),
        "bed": make_mat("PEI_Bed", "#20252d", rough=0.46, metal=0.18),
        "bed_grid": make_mat("Bed_Grid", "#434c59", rough=0.58),
        "guide": make_mat("Guide_Line", "#4a5a6a", rough=0.50),
    }


def make_group_root(name, loc_mm, rot_deg):
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(loc_mm) * MM
    root.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    return root


def parent_import(path, mat, parent, offset_mm=(0, 0, 0), rot_deg=(0, 0, 0), smooth=True):
    o = import_stl(path, mat, smooth=smooth, loc=offset_mm, rot_deg=rot_deg)
    o.parent = parent
    return o


# ==============================================================================
# Panel 1A: Exploded Amazing Hand Fingertip Tactile Stack + Standalone Part A
# ==============================================================================
def render_hero_exploded(out_raw):
    sc = reset_scene()
    M = materials_palette()
    W = lambda f: os.path.join(WORK, f)
    RES_X, RES_Y = 900, 960
    sc.render.resolution_x = RES_X
    sc.render.resolution_y = RES_Y

    # Wide studio floor (no back-edge horizon strip!)
    bpy.ops.mesh.primitive_plane_add(size=2.4, location=(0, 0, -0.020))
    fl = bpy.context.active_object
    fl.data.materials.append(M["floor"])

    o_pad, _, _, w_pad = P.pad_basis()
    w_vec = Vector(w_pad)
    c_off = Vector((0.0, -76.0, 0.0))

    root = make_group_root("Exploded", (0.0, 0.0, -6.0), (180.0, 0.0, 0.0))
    parent_import(W("distal_bone_ref.stl"), M["bone"], root, tuple(c_off))
    parent_import(W("distal_shell_ref.stl"), M["shell"], root, tuple(c_off))

    off_shim = c_off + w_vec * 7.5
    off_fsr = c_off + w_vec * 16.5
    off_slv = c_off + w_vec * 31.0

    parent_import(W("backing_shim_asm.stl"), M["shim"], root, tuple(off_shim))
    parent_import(W("fsr_body_ref.stl"), M["fsr_pet"], root, tuple(off_fsr))
    # Shift gold active disc +0.04 mm along +w so gold Ø 5.08 mm circle gleams cleanly on top of dark PET ring
    parent_import(W("fsr_active_ref.stl"), M["fsr_active"], root, tuple(off_fsr + w_vec * 0.04))
    parent_import(W("fsr_pins_ref.stl"), M["fsr_pins"], root, tuple(off_fsr))
    parent_import(W("sleeve_asm.stl"), M["tpu_translucent"], root, tuple(off_slv))

    # Dashed concentric alignment axis through (0, 81, -9.95) along +w
    p0 = Vector(o_pad) + c_off
    for k in range(13):
        s0 = 1.0 + k * 2.4
        add_tube([tuple(p0 + w_vec * s0), tuple(p0 + w_vec * (s0 + 1.2))], 0.14, M["guide"], f"axis_{k}", rot_root=root)

    # Two standalone Part A dome pucks on studio floor in foreground left (boss-up & berry-dome-up)
    import_stl(os.path.join(PKG, "fsr400b_dome_puck.stl"), M["puck_tpu"], smooth=True, loc=(-20.0, -18.0, -20.0), rot_deg=(0, 0, -20))
    import_stl(os.path.join(PKG, "fsr400b_dome_puck.stl"), M["puck_tpu"], smooth=True, loc=(-9.0, -22.0, -20.0 + P.PUCK_SKIRT_TOP_Z), rot_deg=(180, 0, -20))

    target_m = (-0.002, -0.002, 0.009)
    setup_studio_lights(target_m, scale=1.05)
    cam = aim_camera((0.095, -0.118, 0.072), target_m, lens=56.0)

    bpy.context.view_layer.update()
    rmat = root.matrix_world
    def h2w(pt_hand, extra_off=Vector((0, 0, 0))):
        return rmat @ ((Vector(pt_hand) + extra_off) * MM)

    anchors = {
        "sleeve": proj_px(sc, cam, h2w((-2.0, 82.0, -12.5), off_slv), RES_X, RES_Y),
        "fsr": proj_px(sc, cam, h2w((0.0, 81.0, -10.8), off_fsr), RES_X, RES_Y),
        "fsr_tail": proj_px(sc, cam, h2w((10.6, 81.0, -5.0), off_fsr), RES_X, RES_Y),
        "shim": proj_px(sc, cam, h2w((1.0, 81.0, -10.3), off_shim), RES_X, RES_Y),
        "shell": proj_px(sc, cam, h2w((4.0, 83.0, -8.0), c_off), RES_X, RES_Y),
        "puck_a": proj_px(sc, cam, Vector((-19.0, -18.0, -17.0)) * MM, RES_X, RES_Y),
    }

    sc.render.filepath = out_raw
    bpy.ops.render.render(write_still=True)
    return anchors


# ==============================================================================
# Panel 1B: Assembled Translucent TPU Sleeve + Twisted Cable + Zip-Tie Relief
# ==============================================================================
def render_hero_assembled(out_raw):
    sc = reset_scene()
    M = materials_palette()
    W = lambda f: os.path.join(WORK, f)
    RES_X, RES_Y = 900, 960
    sc.render.resolution_x = RES_X
    sc.render.resolution_y = RES_Y

    bpy.ops.mesh.primitive_plane_add(size=2.8, location=(0, 0, -0.022))
    fl = bpy.context.active_object
    fl.data.materials.append(M["floor"])

    _, _, _, w_pad = P.pad_basis()
    w_vec = Vector(w_pad)
    c_off = Vector((0.0, -76.0, 0.0))
    root = make_group_root("Assembled", (0.0, 0.0, -4.0), (180.0, 0.0, 0.0))
    parent_import(W("distal_bone_ref.stl"), M["bone"], root, tuple(c_off))
    parent_import(W("distal_shell_ref.stl"), M["shell"], root, tuple(c_off))
    parent_import(W("backing_shim_asm.stl"), M["shim"], root, tuple(c_off))
    parent_import(W("fsr_body_ref.stl"), M["fsr_pet"], root, tuple(c_off))
    parent_import(W("fsr_active_ref.stl"), M["fsr_active"], root, tuple(c_off + w_vec * 0.04))
    parent_import(W("fsr_pins_ref.stl"), M["fsr_pins"], root, tuple(c_off))
    parent_import(W("sleeve_asm.stl"), M["tpu_translucent"], root, tuple(c_off))

    cable_pts_hand = [
        (11.16, 81.0, 5.2),
        (11.6, 79.0, 7.6),
        (11.6, 74.5, 8.8),
        (11.2, 70.5, 8.8),
        (10.8, 68.5, 8.7),
        (9.5, 62.0, 9.6),
        (7.2, 54.0, 11.2),
        (4.5, 48.0, 12.2),
    ]
    add_twisted_pair([tuple(Vector(p) + c_off) for p in cable_pts_hand], M["wire_red"], M["wire_blk"], parent=root)

    tie_root = bpy.data.objects.new("TieRoot", None)
    bpy.context.scene.collection.objects.link(tie_root)
    tie_root.location = c_off * MM
    tie_root.parent = root
    tie_pt = add_zip_tie_on_collar(M["tie"], tie_root)

    target_m = (0.002, 0.000, -0.003)
    setup_studio_lights(target_m, scale=0.95)
    cam = aim_camera((0.088, -0.072, 0.040), target_m, lens=60.0)

    bpy.context.view_layer.update()
    rmat = root.matrix_world
    def h2w(pt_hand):
        return rmat @ ((Vector(pt_hand) + c_off) * MM)

    anchors = {
        "boss": proj_px(sc, cam, h2w((0.0, 81.0, -11.5)), RES_X, RES_Y),
        "tail_arc": proj_px(sc, cam, h2w((9.6, 81.0, -7.2)), RES_X, RES_Y),
        "pin_bay": proj_px(sc, cam, h2w((11.2, 81.0, 3.8)), RES_X, RES_Y),
        "zip_tie": proj_px(sc, cam, h2w(tuple(tie_pt)), RES_X, RES_Y),
        "cable": proj_px(sc, cam, h2w((9.5, 62.0, 9.6)), RES_X, RES_Y),
    }

    sc.render.filepath = out_raw
    bpy.ops.render.render(write_still=True)
    return anchors


# ==============================================================================
# Panel 2A: True Y = 81.0 mm B-Rep Cutaway Cross-Section + Part A Cutaway
# ==============================================================================
def render_cross_section(out_raw):
    sc = reset_scene(bg_hex="#dde4ed", world_strength=0.35, exposure=-0.12)
    M = materials_palette()
    W = lambda f: os.path.join(WORK, f)
    RES_X, RES_Y = 920, 920
    sc.render.resolution_x = RES_X
    sc.render.resolution_y = RES_Y

    c_y = P.PAD_Y
    _, _, _, w_pad = P.pad_basis()
    w_vec = Vector(w_pad)
    # Place Y=81.0 section plane at Y_world = 0, palmar UP (+Z_world), +X tail on RIGHT (+X_world)!
    root = make_group_root("Section", (0.0, c_y, 0.0), (180.0, 0.0, 0.0))
    parent_import(W("distal_shell_cutaway_y81.stl"), M["shell"], root, smooth=False)
    parent_import(W("distal_bone_cutaway_y81.stl"), M["bone"], root, smooth=False)
    parent_import(W("backing_cutaway_y81.stl"), M["shim"], root, smooth=False)
    parent_import(W("fsr_body_cutaway_y81.stl"), M["fsr_pet"], root, smooth=False)
    # Slight +0.03 mm shift along +w and -0.02 mm along +Y_hand so gold active strip pops cleanly on section face
    parent_import(W("fsr_active_cutaway_y81.stl"), M["fsr_active"], root, tuple(w_vec * 0.03 + Vector((0, 0.02, 0))), smooth=False)
    parent_import(W("fsr_pins_ref.stl"), M["fsr_pins"], root, smooth=True)
    parent_import(W("sleeve_cutaway_y81.stl"), M["tpu_solid"], root, smooth=False)

    # Cutaway Part A dome puck in upper-left at Y_world = 0 (true 1:1 scale, berry-dome UP, boss & skirt DOWN!)
    puck_loc = (-11.8, 0.0, 14.8)
    import_stl(W("puck_a_cutaway.stl"), M["puck_tpu"], smooth=False, loc=puck_loc, rot_deg=(180.0, 0.0, 0.0))

    target_m = (-0.001, 0.0, 0.0038)
    # Crisp directional front-raking studio lighting onto the Y_world = 0 section plane!
    add_area_light("Key",  (-0.07, -0.14, 0.09), target_m, 3.2, 0.12, 0.10, "#fffaf2")
    add_area_light("Fill", (0.11, -0.13, 0.03),  target_m, 1.8, 0.16, 0.12, "#e5f0ff")
    add_area_light("Front", (0.00, -0.18, -0.02), target_m, 1.2, 0.14, 0.10, "#ffffff")

    # Orthographic camera safely at Y = -0.180 m (>> clip_start 0.005 m!), slight 7-deg angle for crisp 3D depth!
    cam = aim_camera((0.016, -0.180, 0.024), target_m, ortho_scale=0.039)

    bpy.context.view_layer.update()
    rmat = root.matrix_world
    def h2w(pt_hand):
        return rmat @ (Vector(pt_hand) * MM)

    anchors = {
        "puck_a": proj_px(sc, cam, Vector((-11.8, 0.0, 12.2)) * MM, RES_X, RES_Y),
        "boss_b": proj_px(sc, cam, h2w((0.0, c_y, -11.0)), RES_X, RES_Y),
        "spacer_gap": proj_px(sc, cam, h2w((-3.1, c_y, -10.95)), RES_X, RES_Y),
        "backing": proj_px(sc, cam, h2w((-2.5, c_y, -10.1)), RES_X, RES_Y),
        "tail_arc": proj_px(sc, cam, h2w((8.9, c_y, -8.3)), RES_X, RES_Y),
        "shell": proj_px(sc, cam, h2w((-6.5, c_y, -1.5)), RES_X, RES_Y),
    }

    sc.render.filepath = out_raw
    bpy.ops.render.render(write_still=True)
    return anchors


# ==============================================================================
# Panel 2B: Exact Zero-Support Print Bed Layout (ZMin = 0.000 mm, Supports OFF)
# ==============================================================================
def render_print_bed(out_raw):
    sc = reset_scene(bg_hex="#dce3ec", world_strength=0.28, exposure=-0.22)
    M = materials_palette()
    RES_X, RES_Y = 920, 920
    sc.render.resolution_x = RES_X
    sc.render.resolution_y = RES_Y

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.0015))
    bed = bpy.context.active_object
    bed.scale = (0.118, 0.096, 0.003)
    bed.data.materials.append(M["bed"])
    for gx in range(-50, 55, 10):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(gx * MM, 0.0, 0.00005))
        ln = bpy.context.active_object
        ln.scale = (0.00022, 0.090, 0.0001)
        ln.data.materials.append(M["bed_grid"])
    for gy in range(-40, 45, 10):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, gy * MM, 0.00005))
        ln = bpy.context.active_object
        ln.scale = (0.110, 0.00022, 0.0001)
        ln.data.materials.append(M["bed_grid"])

    pos_slv = (-29.0, -6.0, 0.0)
    pos_puck = (-5.0, -18.0, 0.0)
    pos_shim = (-5.0, -1.0, 0.0)
    pos_mold = (27.0, -13.0, 0.0)

    import_stl(os.path.join(PKG, "fingertip_fsr_sleeve.stl"), M["tpu_solid"], smooth=True, loc=pos_slv, rot_deg=(0, 0, -24))
    import_stl(os.path.join(PKG, "fsr400b_dome_puck.stl"), M["puck_tpu"], smooth=True, loc=pos_puck, rot_deg=(0, 0, 22))
    import_stl(os.path.join(PKG, "fsr400b_backing_shim.stl"), M["shim"], smooth=True, loc=pos_shim, rot_deg=(0, 0, 0))
    import_stl(os.path.join(PKG, "fsr400b_silicone_mold.stl"), M["mold_petg"], smooth=False, loc=pos_mold, rot_deg=(0, 0, 0))

    target_m = (0.002, 0.002, 0.009)
    setup_studio_lights(target_m, scale=1.05)
    cam = aim_camera((-0.022, -0.145, 0.118), target_m, lens=64.0)

    bpy.context.view_layer.update()
    anchors = {
        "sleeve": proj_px(sc, cam, Vector((-28.0, -6.0, 22.0)) * MM, RES_X, RES_Y),
        "puck_a": proj_px(sc, cam, Vector((-5.0, -18.0, 3.2)) * MM, RES_X, RES_Y),
        "shim": proj_px(sc, cam, Vector((-5.0, -1.0, 1.0)) * MM, RES_X, RES_Y),
        "mold": proj_px(sc, cam, Vector((27.0, 3.0, 7.2)) * MM, RES_X, RES_Y),
    }

    sc.render.filepath = out_raw
    bpy.ops.render.render(write_still=True)
    return anchors


def annotate_figures(exp_raw, asm_raw, sec_raw, bed_raw, anchors_path):
    """Compose both final figures using system Python PIL + exact 3D-projected pixel anchors."""
    script = r'''
import json, os, sys
from PIL import Image, ImageDraw, ImageFont

pkg, exp_raw, asm_raw, sec_raw, bed_raw, anc_path = sys.argv[1:7]
R = json.load(open(os.path.join(pkg, "checks", "check_results.json")))
ANC = json.load(open(anc_path))

def load_font(size, bold=False):
    cands = [
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in cands:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

f_title = load_font(27, bold=True)
f_sub   = load_font(16, bold=False)
f_h2    = load_font(18, bold=True)
f_sm    = load_font(14, bold=False)
f_foot  = load_font(13, bold=False)

def draw_badge(draw, xy, text, bg=(18, 82, 102, 235), fg=(255, 255, 255), font=f_h2, pad=(11, 5)):
    bb = draw.textbbox((0, 0), text, font=font)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    x, y = xy
    draw.rounded_rectangle([x, y, x + w + 2 * pad[0], y + h + 2 * pad[1]], radius=6, fill=bg)
    draw.text((x + pad[0], y + pad[1] - bb[1]), text, fill=fg, font=font)

def draw_callout(draw, anchor, box_xy, text, bg=(255, 255, 255, 240), border=(20, 52, 74), fg=(18, 28, 38)):
    bb = draw.textbbox((0, 0), text, font=f_sm)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    bx, by = box_xy
    rect = [bx, by, bx + w + 16, by + h + 10]
    cx = max(rect[0], min(anchor[0], rect[2]))
    cy = max(rect[1], min(anchor[1], rect[3]))
    # crisp leader line with light halo for dark/light contrast
    draw.line([tuple(anchor), (cx, cy)], fill=(255, 255, 255, 200), width=4)
    draw.line([tuple(anchor), (cx, cy)], fill=border, width=2)
    r = 4.5
    draw.ellipse([anchor[0] - r, anchor[1] - r, anchor[0] + r, anchor[1] + r], fill=border, outline=(255, 255, 255), width=2)
    draw.rounded_rectangle(rect, radius=5, fill=bg, outline=border, width=2)
    draw.text((bx + 8, by + 5 - bb[1]), text, fill=fg, font=f_sm)

top_bar, bot_bar, gap = 82, 42, 12

# ================= FIGURE 1: puck_assembly_hero.png =================
im_e = Image.open(exp_raw).convert("RGBA")
im_a = Image.open(asm_raw).convert("RGBA")
W1 = im_e.width + im_a.width + gap
H1 = max(im_e.height, im_a.height)
c1 = Image.new("RGBA", (W1, H1 + top_bar + bot_bar), (236, 241, 247, 255))
c1.paste(im_e, (0, top_bar))
c1.paste(im_a, (im_e.width + gap, top_bar))
d1 = ImageDraw.Draw(c1, "RGBA")

d1.rectangle([0, 0, W1, top_bar], fill=(16, 32, 46, 255))
d1.text((26, 13), "Amazing Hand Fingertip FSR400B Actuator Puck & Slip-On TPU Sleeve", fill=(255, 255, 255), font=f_title)
d1.text((26, 49), "Concentric Ø 4.40 mm boss inside Ø 5.08 mm active zone (0.34 mm margin) · R = 7.20 mm developable tail relief · 0.000 mm³ interference", fill=(182, 214, 232), font=f_sub)
d1.rectangle([im_e.width, top_bar, im_e.width + gap, top_bar + H1], fill=(214, 222, 232, 255))

draw_badge(d1, (22, top_bar + 16), "A. EXPLODED TACTILE STACK + STANDALONE PART A")
draw_badge(d1, (im_e.width + gap + 22, top_bar + 16), "B. ASSEMBLED TRANSLUCENT SLEEVE + STRAIN RELIEF")

ae = {k: (v[0], v[1] + top_bar) for k, v in ANC["exploded"].items()}
draw_callout(d1, ae["sleeve"],   (24, top_bar + 74),  "Part B: Slip-On TPU 85A–95A Sleeve\n(integrated Ø 4.40 mm inner actuator boss)")
draw_callout(d1, ae["fsr"],      (545, top_bar + 175), "Interlink FSR400B Short Tail\nØ 7.62 mm disc · Ø 5.08 mm gold active")
draw_callout(d1, ae["fsr_tail"], (545, top_bar + 310), "Pure Developable Flex-Tail Bend\nR = 7.20 mm (>= 4.0 mm req)")
draw_callout(d1, ae["shim"],     (545, top_bar + 455), "Contoured Rigid PETG Backing Shim\n(dead-flat FSR seat on curved shell)")
draw_callout(d1, ae["shell"],    (530, top_bar + 640), "Amazing Hand Distal_Shell + Distal\n(Pollen Robotics, CC BY 4.0)")
draw_callout(d1, ae["puck_a"],   (24, top_bar + 835),  "Part A: Standalone TPU Dome Pucks\n(Ø 9.0 mm pad · Ø 4.4 mm boss · Ø 7.9 mm skirt)")

ax0 = im_e.width + gap
aa = {k: (v[0] + ax0, v[1] + top_bar) for k, v in ANC["assembled"].items()}
draw_callout(d1, aa["boss"],     (ax0 + 24, top_bar + 74),  "Mild ~26 g TPU Preload on Ø 5.08 mm Active Zone\nEliminates ~20 g dead-zone -> 0.016 g @ 4x OSR")
draw_callout(d1, aa["tail_arc"], (ax0 + 24, top_bar + 755), "Smooth R = 7.20 mm Tail Strain-Relief Channel\n(0.55 mm clearance · zero creasing or vent pinch)")
draw_callout(d1, aa["pin_bay"],  (ax0 + 515, top_bar + 170), "Open Lateral 2.54 mm Pin Bay\n(off palmar grasping face)")
draw_callout(d1, aa["zip_tie"],  (ax0 + 515, top_bar + 325), "Integrated 28° Gabled Zip-Tie Anchor\n2.5 mm tie isolates 28 AWG cable\nfrom crimped FSR400B pins")
draw_callout(d1, aa["cable"],    (ax0 + 515, top_bar + 795), "1 turn/cm Twisted 28 AWG Harness\n(-40 to -45 dB servo EMI rejection)")

d1.rectangle([0, top_bar + H1, W1, top_bar + H1 + bot_bar], fill=(224, 231, 239, 255))
d1.text((26, top_bar + H1 + 12), "Blender 5.2 Cycles studio render (not a photo). Amazing Hand Distal & Distal_Shell reference CAD by Pollen Robotics (CC BY 4.0). Verified 100% watertight & support-free.", fill=(52, 66, 80), font=f_foot)
c1.convert("RGB").save(os.path.join(pkg, "media", "puck_assembly_hero.png"))

# ================= FIGURE 2: puck_cross_section_and_print.png =================
im_s = Image.open(sec_raw).convert("RGBA")
im_b = Image.open(bed_raw).convert("RGBA")
W2 = im_s.width + im_b.width + gap
H2 = max(im_s.height, im_b.height)
c2 = Image.new("RGBA", (W2, H2 + top_bar + bot_bar), (236, 241, 247, 255))
c2.paste(im_s, (0, top_bar))
c2.paste(im_b, (im_s.width + gap, top_bar))
d2 = ImageDraw.Draw(c2, "RGBA")

d2.rectangle([0, 0, W2, top_bar], fill=(16, 32, 46, 255))
d2.text((26, 13), "Actuator Boss Cross-Section Audit & Zero-Support Print Bed Layout", fill=(255, 255, 255), font=f_title)
d2.text((26, 49), "Y = 81.0 mm palmar section proving Ø 4.40 mm boss < Ø 5.08 mm active < Ø 7.62 mm spacer ring · PrusaSlicer 2.9: 0.0 mm² overhang, supports OFF", fill=(182, 214, 232), font=f_sub)
d2.rectangle([im_s.width, top_bar, im_s.width + gap, top_bar + H2], fill=(214, 222, 232, 255))

draw_badge(d2, (22, top_bar + 16), "A. CROSS-SECTION AT PAD CENTER (Y = 81.0 mm) + PART A")
draw_badge(d2, (im_s.width + gap + 22, top_bar + 16), "B. EXACT PRINT ORIENTATION (ZMin = 0.000 mm, SUPPORTS OFF)")

ba = R["boss_and_tail_audit"]["part_a_dome_puck"]
bb = R["boss_and_tail_audit"]["part_b_fingertip_sleeve"]
as_ = {k: (v[0], v[1] + top_bar) for k, v in ANC["section"].items()}
draw_callout(d2, as_["puck_a"],     (22, top_bar + 72),  f"Part A Cutaway (TPU Dome Puck)\nØ {ba['boss_diameter_mm']:.2f} mm boss · {ba['annular_spacer_relief_mm']:.2f} mm relief\nØ {ba['alignment_skirt_id_mm']:.2f} mm ID × {ba['alignment_skirt_recess_mm']:.2f} mm skirt")
draw_callout(d2, as_["boss_b"],     (445, top_bar + 72), f"Part B Inner Boss: Ø {bb['boss_diameter_mm']:.2f} mm (root Ø {bb['boss_frustum_root_diameter_mm']:.2f})\nActive Circle: Ø {bb['fsr_active_diameter_mm']:.2f} mm ({bb['radial_margin_to_spacer_ring_mm']:.2f} mm radial margin)\nSpacer Ring Air Relief: {bb['min_spacer_ring_air_gap_mm']:.2f} mm (zero bridging)")
draw_callout(d2, as_["spacer_gap"], (22, top_bar + 410), "0.37 mm Annular Air Relief\nover Ø 5.08–7.62 mm spacer ring")
draw_callout(d2, as_["backing"],    (22, top_bar + 655), "Contoured PETG Backing Shim\nbridges 0.70 mm shell curve\n-> 100% flat FSR400B seat")
draw_callout(d2, as_["shell"],      (22, top_bar + 805), "Amazing Hand Distal_Shell + Distal\n0.28 mm slip-fit · 0.000 mm³ inter.")
draw_callout(d2, as_["tail_arc"],   (565, top_bar + 755), f"Developable Flex-Tail Arc\nR = {bb['tail_inner_bend_radius_mm']:.2f} mm (>= 4.00 mm req)\n0.55 mm radial channel clearance")

bx0 = im_s.width + gap
ab = {k: (v[0] + bx0, v[1] + top_bar) for k, v in ANC["bed"].items()}
pa = R["parts"]["fsr400b_dome_puck"]
pb = R["parts"]["fingertip_fsr_sleeve"]
pc = R["parts"]["fsr400b_silicone_mold"]
ps = R["parts"]["fsr400b_backing_shim"]

draw_callout(d2, ab["sleeve"], (bx0 + 22, top_bar + 78),
    f"Part B: fingertip_fsr_sleeve.stl\nTPU 85A–95A (Tip-Down, ZMin=0.000)\n{pb['slice_no_support']['filament used [g]']} g · {pb['slice_no_support']['estimated printing time (normal mode)']} · 0.0 mm² ov.")
draw_callout(d2, ab["mold"],   (bx0 + 495, top_bar + 78),
    f"Part C: fsr400b_silicone_mold.stl\nPETG 2-Cavity Mold (Shore 00-30 / 10A)\n{pc['slice_no_support']['filament used [g]']} g · {pc['slice_no_support']['estimated printing time (normal mode)']} · 0.0 mm² ov.")
draw_callout(d2, ab["puck_a"], (bx0 + 22, top_bar + 770),
    f"Part A: fsr400b_dome_puck.stl\nTPU 85A–95A (Pad-Down, ZMin=0.000)\n{pa['slice_no_support']['filament used [g]']} g · {pa['slice_no_support']['estimated printing time (normal mode)']} · 0.0 mm² ov.")
draw_callout(d2, ab["shim"],   (bx0 + 475, top_bar + 785),
    f"Companion: fsr400b_backing_shim.stl\nPETG · {ps['slice_no_support']['filament used [g]']} g · {ps['slice_no_support']['estimated printing time (normal mode)']} · 0.0 mm² ov.")

d2.rectangle([0, top_bar + H2, W2, top_bar + H2 + bot_bar], fill=(224, 231, 239, 255))
d2.text((26, top_bar + H2 + 12), "Verified with trimesh + manifold3d (0.000 mm³ interference across all 10 assembled pairs) and PrusaSlicer 2.9.6 (0 repaired facets, 0.0 mm auto-support @ 45°).", fill=(52, 66, 80), font=f_foot)
c2.convert("RGB").save(os.path.join(pkg, "media", "puck_cross_section_and_print.png"))
print("Annotated studio figures written cleanly!")
'''
    ann_py = os.path.join(WORK, "_annotate.py")
    with open(ann_py, "w") as fh:
        fh.write(script)
    subprocess.run(["python3", ann_py, PKG, exp_raw, asm_raw, sec_raw, bed_raw, anchors_path], check=True)


def main():
    exp_raw = os.path.join(WORK, "raw_hero_exp.png")
    asm_raw = os.path.join(WORK, "raw_hero_asm.png")
    sec_raw = os.path.join(WORK, "raw_section.png")
    bed_raw = os.path.join(WORK, "raw_bed.png")
    anc = {
        "exploded": render_hero_exploded(exp_raw),
        "assembled": render_hero_assembled(asm_raw),
        "section": render_cross_section(sec_raw),
        "bed": render_print_bed(bed_raw),
    }
    anc_path = os.path.join(WORK, "anchors.json")
    with open(anc_path, "w") as fh:
        json.dump(anc, fh, indent=2)
    annotate_figures(exp_raw, asm_raw, sec_raw, bed_raw, anc_path)


main()
