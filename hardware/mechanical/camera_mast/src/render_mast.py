"""Blender Cycles studio renderer for the modular 3K carbon-fiber camera mast kit.

Run headless:
    blender -b --factory-startup -P render_mast.py -- \
        --mech <camera_mast dir> --work <work dir> --out <media dir> \
        [--samples 64] [--res 1600x1200]
"""
import math
import os
import sys

import bpy
from mathutils import Euler, Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
A = {}
i = 0
while i < len(argv):
    A[argv[i].lstrip("-")] = argv[i + 1]
    i += 2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

MECH = A["mech"]
WORK = A["work"]
OUT = A["out"]
SAMPLES = int(A.get("samples", "64"))
RES = [int(v) for v in A.get("res", "1600x1200").split("x")]
MM = 0.001

os.makedirs(OUT, exist_ok=True)


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[k:k + 2], 16) / 255.0 for k in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c)


def make_mat(name, rgb, rough=0.4, metal=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
    return m


def make_carbon_mat():
    """Procedural 3K twill carbon-fiber shader (matte-satin dark weave)."""
    m = bpy.data.materials.new("3K Carbon Fiber")
    m.use_nodes = True
    nt = m.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.34
    bsdf.inputs["Metallic"].default_value = 0.15
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.35
        bsdf.inputs["Coat Roughness"].default_value = 0.22

    tc = nodes.new("ShaderNodeTexCoord")
    mp = nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (180.0, 180.0, 180.0)
    mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(45.0))
    ck = nodes.new("ShaderNodeTexChecker")
    ck.inputs["Scale"].default_value = 4.0
    ck.inputs["Color1"].default_value = (*srgb("#191b1f"), 1.0)
    ck.inputs["Color2"].default_value = (*srgb("#2c3037"), 1.0)
    links.new(tc.outputs["Object"], mp.inputs["Vector"])
    links.new(mp.outputs["Vector"], ck.inputs["Vector"])
    links.new(ck.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = True
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    gpu = None
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for dev_type in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
            try:
                prefs.compute_device_type = dev_type
            except TypeError:
                continue
            prefs.get_devices()
            devs = [d for d in prefs.devices if d.type == dev_type]
            if devs:
                for d in prefs.devices:
                    d.use = d.type == dev_type
                scene.cycles.device = "GPU"
                gpu = dev_type
                break
    except Exception:
        pass
    scene.render.resolution_x, scene.render.resolution_y = RES
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass

    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*srgb("#eef1f5"), 1.0)
    bg.inputs["Strength"].default_value = 0.28

    mats = {
        "petg": make_mat("PETG orange", srgb("#d95b16"), rough=0.36, coat=0.25),
        "petg_alt": make_mat("PETG charcoal", srgb("#2e343d"), rough=0.38, coat=0.20),
        "carbon": make_carbon_mat(),
        "steel": make_mat("steel", srgb("#c0c4ca"), rough=0.26, metal=1.0),
        "dark_steel": make_mat("dark steel", srgb("#3c4046"), rough=0.35, metal=0.9),
        "cam_body": make_mat("webcam body", srgb("#23262c"), rough=0.42, coat=0.15),
        "cam_lens": make_mat("lens", srgb("#0a0d12"), rough=0.10, coat=1.0),
        "cam_ring": make_mat("lens ring", srgb("#c73a2b"), rough=0.35, metal=0.6),
        "cable": make_mat("USB cable", srgb("#1c1e22"), rough=0.58),
        "bed": make_mat("PEI bed", srgb("#31353c"), rough=0.55),
        "floor": make_mat("studio floor", srgb("#dde2e8"), rough=0.72),
    }

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_start = 0.005
    cam.data.clip_end = 10.0
    return scene, cam, mats, gpu


def add_area_light(name, loc, target, size, energy, color=(1.0, 1.0, 1.0)):
    li = bpy.data.lights.new(name, "AREA")
    li.size = size
    li.energy = energy
    li.color = color
    o = bpy.data.objects.new(name, li)
    bpy.context.scene.collection.objects.link(o)
    o.location = Vector(loc)
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


def add_studio_lights(target, scale=1.0):
    t = Vector(target)
    add_area_light("key", t + Vector((-0.45, -0.55, 0.70)) * scale, t, 0.55 * scale, 26.0 * (scale ** 2))
    add_area_light("fill", t + Vector((0.60, -0.25, 0.40)) * scale, t, 0.75 * scale, 11.0 * (scale ** 2))
    add_area_light("rim", t + Vector((0.15, 0.65, 0.50)) * scale, t, 0.50 * scale, 15.0 * (scale ** 2))


def orbit(cam, target, az_deg, el_deg, dist, lens=55.0):
    az, el = math.radians(az_deg), math.radians(el_deg)
    t = Vector(target)
    loc = t + dist * Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
    cam.location = loc
    cam.rotation_euler = (t - loc).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens


def import_stl(path, material, loc_mm=(0, 0, 0), rot_deg=(0, 0, 0), smooth=True):
    bpy.ops.wm.stl_import(filepath=path, global_scale=MM)
    o = bpy.context.selected_objects[0]
    o.data.materials.clear()
    o.data.materials.append(material)
    o.location = Vector(loc_mm) * MM
    o.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    if smooth:
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(32))
        except Exception:
            pass
    return o


def add_cf_tube(x_mm, y_mm, z0_mm, z1_mm, material):
    h = (z1_mm - z0_mm) * MM
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=(P.TUBE_OD / 2.0) * MM, depth=h,
        location=(x_mm * MM, y_mm * MM, ((z0_mm + z1_mm) / 2.0) * MM),
    )
    o = bpy.context.active_object
    o.data.materials.append(material)
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
    except Exception:
        pass
    return o


def add_webcam_standin(loc_mm, pitch_deg, mats):
    """Compact stylized EMEET C960 / PIXY-style USB webcam stand-in seated on the camera platform."""
    root = bpy.data.objects.new("webcam", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(loc_mm) * MM
    root.rotation_euler = Euler((0.0, math.radians(pitch_deg), 0.0), "XYZ")

    def part_box(c, sz, mat):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=Vector(c) * MM)
        o = bpy.context.active_object
        o.scale = Vector(sz) * MM
        o.data.materials.append(mat)
        o.parent = root
        return o

    def part_cyl(c, r, h, mat, rot_y=90.0):
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=r * MM, depth=h * MM, location=Vector(c) * MM)
        o = bpy.context.active_object
        o.rotation_euler = Euler((0.0, math.radians(rot_y), 0.0), "XYZ")
        o.data.materials.append(mat)
        o.parent = root
        return o

    # Tripod base block + neck + webcam body + lens bezel + lens glass + thumbscrew knob underneath
    part_box((0, 0, 5.0), (24.0, 26.0, 10.0), mats["cam_body"])
    part_box((2.0, 0, 22.0), (26.0, 62.0, 24.0), mats["cam_body"])
    part_cyl((16.5, 0, 22.0), 9.5, 7.0, mats["cam_ring"])
    part_cyl((19.5, 0, 22.0), 7.5, 3.0, mats["cam_lens"])
    # Knurled 1/4"-20 thumbscrew knob underneath the 5 mm mounting plate
    part_cyl((0.0, 0, -10.5), 9.0, 10.0, mats["dark_steel"], rot_y=0.0)
    return root


def add_usb_cable(pts_mm, material):
    cu = bpy.data.curves.new("usb_cable", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 2.1 * MM
    cu.bevel_resolution = 4
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts_mm) - 1)
    for p, q in zip(sp.points, pts_mm):
        p.co = (q[0] * MM, q[1] * MM, q[2] * MM, 1.0)
    o = bpy.data.objects.new("usb_cable", cu)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(material)
    return o


def add_floor(z_mm=-0.2, size_m=4.0, mat=None):
    bpy.ops.mesh.primitive_plane_add(size=size_m, location=(0, 0, z_mm * MM))
    o = bpy.context.active_object
    o.data.materials.append(mat)
    return o


# ==============================================================================
# SHOT 1: Full Stacked Mast Assembly Hero (1-tube 535 mm deck mast + 2-tube 935 mm coupled mast)
def render_assembly_hero():
    scene, cam, mats, gpu = reset_scene()
    print("Cycles device:", gpu or "CPU", "| Rendering mast_assembly_hero.png...")
    add_floor(-0.2, 20.0, mats["floor"])

    # --- LEFT: 1-tube Deck / Bench Mast (~535 mm simulator deck height, rigid 48.4 deg head) ---
    lx = -170.0
    import_stl(os.path.join(MECH, "cf_mast_base.stl"), mats["petg"], (lx, 0, 0))
    import_stl(os.path.join(WORK, "fast_base_screws.stl"), mats["steel"], (lx, 0, 0))
    import_stl(os.path.join(WORK, "fast_base_nuts.stl"), mats["steel"], (lx, 0, 0))
    add_cf_tube(lx, 0, P.BASE["seat_z"], P.BASE["seat_z"] + P.TUBE_LEN, mats["carbon"])
    z_h1 = P.BASE["seat_z"] + P.TUBE_LEN - P.CAM_HEAD["height"] + 6.0  # 474 mm -> lens ~520 mm
    import_stl(os.path.join(MECH, "cf_mast_camera_head.stl"), mats["petg"], (lx, 0, z_h1))
    import_stl(os.path.join(WORK, "fast_head_screws.stl"), mats["steel"], (lx, 0, z_h1))
    import_stl(os.path.join(WORK, "fast_head_nuts.stl"), mats["steel"], (lx, 0, z_h1))
    pitch = math.radians(P.CAM_HEAD["pitch_deg"])
    slope_L = P.CAM_HEAD["height"] / math.sin(pitch)
    cx1 = lx + P.CAM_HEAD["plate_top_x"] + (slope_L / 2.0) * math.cos(pitch)
    cz1 = z_h1 + P.CAM_HEAD["height"] - (slope_L / 2.0) * math.sin(pitch)
    add_webcam_standin((cx1, 0, cz1), P.CAM_HEAD["pitch_deg"], mats)
    for cz in (190.0, 360.0):
        import_stl(os.path.join(MECH, "cf_mast_cable_clip.stl"), mats["petg"], (lx, 0, cz))
    add_usb_cable([(lx + 10, 0, z_h1 + 25), (lx - 15.5, 0, 370), (lx - 15.5, 0, 195), (lx - 15.5, 0, 30), (lx - 60, -25, 2.5)], mats["cable"])

    # --- RIGHT: 2-tube Coupled Mast (1012 mm tube top, tilt clevis head at 935 mm AgriPup ground height!) ---
    rx = 170.0
    z_t1 = P.BASE["seat_z"]
    z_coup = z_t1 + P.TUBE_LEN - P.COUPLER["engage"]      # 468 mm
    z_t2 = z_t1 + P.TUBE_LEN + P.COUPLER["stop_h"]        # 512 mm
    z_h2 = 900.0                                          # lens ~935 mm above base (adjustable 590..1040 mm!)
    import_stl(os.path.join(MECH, "cf_mast_base.stl"), mats["petg"], (rx, 0, 0))
    import_stl(os.path.join(WORK, "fast_base_screws.stl"), mats["steel"], (rx, 0, 0))
    import_stl(os.path.join(WORK, "fast_base_nuts.stl"), mats["steel"], (rx, 0, 0))
    add_cf_tube(rx, 0, z_t1, z_t1 + P.TUBE_LEN, mats["carbon"])
    import_stl(os.path.join(MECH, "cf_mast_coupler.stl"), mats["petg"], (rx, 0, z_coup))
    import_stl(os.path.join(WORK, "fast_coupler_screws.stl"), mats["steel"], (rx, 0, z_coup))
    import_stl(os.path.join(WORK, "fast_coupler_nuts.stl"), mats["steel"], (rx, 0, z_coup))
    add_cf_tube(rx, 0, z_t2, z_t2 + P.TUBE_LEN, mats["carbon"])
    import_stl(os.path.join(MECH, "cf_mast_camera_tilt_clamp.stl"), mats["petg"], (rx, 0, z_h2))
    import_stl(os.path.join(WORK, "fast_tilt_screws.stl"), mats["steel"], (rx, 0, z_h2))
    import_stl(os.path.join(WORK, "fast_tilt_nuts.stl"), mats["steel"], (rx, 0, z_h2))
    import_stl(os.path.join(WORK, "fast_clevis_screws.stl"), mats["steel"], (rx, 0, z_h2))
    import_stl(os.path.join(WORK, "fast_clevis_nuts.stl"), mats["steel"], (rx, 0, z_h2))
    px, pz = P.TILT["pivot_xz"]
    pl = import_stl(os.path.join(WORK, "tilt_plate_local.stl"), mats["petg"], (rx + px, 0, z_h2 + pz), (0, P.SIM_PITCH_DOWN_DEG, 0))
    th = math.radians(P.SIM_PITCH_DOWN_DEG)
    sx, sz = P.TILT["slot_center_x"], P.TILT["plate_z_bot"] + P.TILT["plate_t"]
    wx2 = rx + px + sx * math.cos(th) + sz * math.sin(th)
    wz2 = z_h2 + pz - sx * math.sin(th) + sz * math.cos(th)
    add_webcam_standin((wx2, 0, wz2), P.SIM_PITCH_DOWN_DEG, mats)
    for cz in (210.0, 400.0, 650.0, 820.0):
        import_stl(os.path.join(MECH, "cf_mast_cable_clip.stl"), mats["petg"], (rx, 0, cz))
    add_usb_cable([
        (rx + 25, 0, z_h2 + 22), (rx - 15.5, 0, 825), (rx - 15.5, 0, 655),
        (rx - 15.5, 0, 405), (rx - 15.5, 0, 215), (rx - 15.5, 0, 30), (rx - 65, -25, 2.5),
    ], mats["cable"])

    tgt = (10.0 * MM, 0.0, 0.51)
    add_studio_lights(tgt, scale=2.6)
    orbit(cam, tgt, az_deg=-52.0, el_deg=14.0, dist=2.35, lens=50.0)
    scene.render.filepath = os.path.join(OUT, "mast_assembly_hero.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 2: Close-Up Studio Lineup of All Core Printable Parts
def render_parts_closeup():
    scene, cam, mats, _ = reset_scene()
    print("Rendering mast_parts_closeup.png...")
    add_floor(-0.2, 10.0, mats["floor"])

    # Back row: Base, Coupler, Rigid Camera Head
    import_stl(os.path.join(MECH, "cf_mast_base.stl"), mats["petg"], (-62, 26, 0), (0, 0, -25))
    import_stl(os.path.join(MECH, "cf_mast_coupler.stl"), mats["petg"], (2, 30, 0), (0, 0, -35))
    import_stl(os.path.join(MECH, "cf_mast_camera_head.stl"), mats["petg"], (68, 30, 0), (0, 0, -145))

    # Front row: Fit Gauge (labels clearly visible!), Spigot, Cable Clip (generous spacing)
    import_stl(os.path.join(MECH, "cf_mast_fit_gauge.stl"), mats["petg"], (-84, -36, 0), (0, 0, 0))
    import_stl(os.path.join(MECH, "cf_mast_spigot.stl"), mats["petg_alt"], (44, -48, 0), (0, 0, 12))
    import_stl(os.path.join(MECH, "cf_mast_cable_clip.stl"), mats["petg"], (86, -16, 0), (0, 0, -35))

    tgt = (10.0 * MM, 0.0, 24.0 * MM)
    add_studio_lights(tgt, scale=0.68)
    orbit(cam, tgt, az_deg=-68.0, el_deg=34.0, dist=0.41, lens=55.0)
    scene.render.filepath = os.path.join(OUT, "mast_parts_closeup.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 3: Exploded View of Inline Coupler Joint (CF tubes + coupler + spigot + M3 hardware)
def render_exploded_coupler():
    scene, cam, mats, _ = reset_scene()
    print("Rendering mast_exploded_coupler.png...")
    add_floor(-95.0, 12.0, mats["floor"])

    # Center coupler at Z = 0..84 mm
    import_stl(os.path.join(MECH, "cf_mast_coupler.stl"), mats["petg"], (0, 0, 0))
    # Exploded M3 screws (+Y) and hex nuts (-Y)
    import_stl(os.path.join(WORK, "fast_coupler_screws.stl"), mats["steel"], (0, 26, 0))
    import_stl(os.path.join(WORK, "fast_coupler_nuts.stl"), mats["steel"], (0, -24, 0))
    # Exploded lower & upper carbon tubes
    add_cf_tube(0, 0, -95.0, -18.0, mats["carbon"])
    add_cf_tube(0, 0, 102.0, 180.0, mats["carbon"])
    # Optional internal spigot shown offset to -X side vertically to clearly show cross-ply alignment core
    import_stl(os.path.join(MECH, "cf_mast_spigot.stl"), mats["petg_alt"], (-36, 0, 74), (0, 90, 0))

    tgt = (-4.0 * MM, 0.0, 42.0 * MM)
    add_studio_lights(tgt, scale=0.75)
    orbit(cam, tgt, az_deg=-38.0, el_deg=18.0, dist=0.42, lens=55.0)
    scene.render.filepath = os.path.join(OUT, "mast_exploded_coupler.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 4: Side-by-Side Detail of Rigid 48.4 deg Head & Adjustable 0-60 deg Tilt Clevis
def render_camera_heads():
    scene, cam, mats, _ = reset_scene()
    print("Rendering mast_camera_heads.png...")
    add_floor(-28.0, 10.0, mats["floor"])

    # Left: Rigid 48.4 deg head on CF stub
    lx = -55.0
    add_cf_tube(lx, 0, -28.0, 42.0, mats["carbon"])
    import_stl(os.path.join(MECH, "cf_mast_camera_head.stl"), mats["petg"], (lx, 0, 0))
    import_stl(os.path.join(WORK, "fast_head_screws.stl"), mats["steel"], (lx, 0, 0))
    import_stl(os.path.join(WORK, "fast_head_nuts.stl"), mats["steel"], (lx, 0, 0))

    # Right: Adjustable 0-60 deg dual-M3 tilt clevis assembled at 48.4 deg on CF stub
    rx = 48.0
    add_cf_tube(rx, 0, -28.0, 42.0, mats["carbon"])
    import_stl(os.path.join(MECH, "cf_mast_camera_tilt_clamp.stl"), mats["petg"], (rx, 0, 0))
    import_stl(os.path.join(WORK, "fast_tilt_screws.stl"), mats["steel"], (rx, 0, 0))
    import_stl(os.path.join(WORK, "fast_tilt_nuts.stl"), mats["steel"], (rx, 0, 0))
    import_stl(os.path.join(WORK, "fast_clevis_screws.stl"), mats["steel"], (rx, 0, 0))
    import_stl(os.path.join(WORK, "fast_clevis_nuts.stl"), mats["steel"], (rx, 0, 0))
    px, pz = P.TILT["pivot_xz"]
    import_stl(os.path.join(WORK, "tilt_plate_local.stl"), mats["petg_alt"],
               (rx + px, 0, pz), (0, P.SIM_PITCH_DOWN_DEG, 0))

    tgt = (14.0 * MM, 0.0, 18.0 * MM)
    add_studio_lights(tgt, scale=0.65)
    orbit(cam, tgt, az_deg=-52.0, el_deg=26.0, dist=0.33, lens=55.0)
    scene.render.filepath = os.path.join(OUT, "mast_camera_heads.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 5: Full Zero-Support Print Bed Layout (250 x 210 mm PEI bed)
def render_print_layout():
    scene, cam, mats, _ = reset_scene()
    print("Rendering mast_print_layout.png...")

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, -2.0 * MM))
    bed = bpy.context.active_object
    bed.scale = (250.0 * MM, 210.0 * MM, 4.0 * MM)
    bed.data.materials.append(mats["bed"])

    # Place all 8 STL parts cleanly in their exact zero-support print orientation (generous clearance, zero overlap!)
    import_stl(os.path.join(MECH, "cf_mast_base.stl"), mats["petg"], (-75, 48, 0))
    import_stl(os.path.join(MECH, "cf_mast_coupler.stl"), mats["petg"], (-12, 52, 0))
    import_stl(os.path.join(MECH, "cf_mast_camera_head.stl"), mats["petg"], (50, 50, 0))
    import_stl(os.path.join(MECH, "cf_mast_camera_tilt_clamp.stl"), mats["petg"], (-75, -24, 0))
    import_stl(os.path.join(MECH, "cf_mast_camera_tilt_plate.stl"), mats["petg"], (-6, -24, 0))
    import_stl(os.path.join(MECH, "cf_mast_spigot.stl"), mats["petg_alt"], (52, -16, 0))
    import_stl(os.path.join(MECH, "cf_mast_cable_clip.stl"), mats["petg"], (72, -62, 0))
    import_stl(os.path.join(MECH, "cf_mast_cable_clip.stl"), mats["petg"], (106, -62, 0))
    import_stl(os.path.join(MECH, "cf_mast_fit_gauge.stl"), mats["petg"], (-108, -76, 0))

    tgt = (0.0, -5.0 * MM, 18.0 * MM)
    add_studio_lights(tgt, scale=0.80)
    orbit(cam, tgt, az_deg=-70.0, el_deg=42.0, dist=0.45, lens=50.0)
    scene.render.filepath = os.path.join(OUT, "mast_print_layout.png")
    bpy.ops.render.render(write_still=True)


def main():
    render_assembly_hero()
    render_parts_closeup()
    render_exploded_coupler()
    render_camera_heads()
    render_print_layout()
    print("All 5 studio renders complete!")


main()
