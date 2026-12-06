"""Blender Cycles studio renderer for the 2-DOF 50 cm 3-Rod Ruled-Hyperboloid Carbon-Fiber Camera Arm.

Renders 4 studio PNGs (1600x1200, AgX, Cycles GPU/CPU denoised):
    1. hyper_arm_hero.png             (Home 0/45 deg with webcam + Overhead 30/75 deg with ESP32-CAM)
    2. hyper_arm_exploded_base.png    (Exploded 2-DOF base, red S2000ML pan/pitch servos, 25T discs, M4 pivot, root hub)
    3. hyper_arm_lattice_closeup.png  (Macro close-up of the 3-rod twisted hyperboloid waist, rings 1/2/3 & tip head)
    4. hyper_arm_print_layout.png     (All 8 zero-support PETG parts on a 350x350 mm Creality K2 Plus PEI bed)

Run headless:
    blender -b --factory-startup -P render_arm.py -- \
        --mech <cam_arm_hyperboloid dir> --work <work dir> --out <media dir> \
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
    """Satin pultruded unidirectional carbon-fiber rod material (deep charcoal sheen)."""
    m = bpy.data.materials.new("Pultruded Carbon Rod")
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*srgb("#181a1f"), 1.0)
    bsdf.inputs["Roughness"].default_value = 0.28
    bsdf.inputs["Metallic"].default_value = 0.22
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.45
        bsdf.inputs["Coat Roughness"].default_value = 0.18
    return m


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = True
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 12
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
    bg.inputs["Color"].default_value = (*srgb("#edf1f6"), 1.0)
    bg.inputs["Strength"].default_value = 0.30

    mats = {
        "petg": make_mat("PETG orange", srgb("#c84608"), rough=0.36, coat=0.25),
        "petg_ring": make_mat("PETG orange bright", srgb("#d6530f"), rough=0.35, coat=0.28),
        "petg_dark": make_mat("PETG charcoal", srgb("#2c323b"), rough=0.38, coat=0.20),
        "carbon": make_carbon_mat(),
        # Authentic Surpass Hobby S2000ML crimson-red anodized aluminum center heatsink + matte-black end caps
        "servo_red": make_mat("S2000ML red alu", srgb("#be1822"), rough=0.25, metal=0.88, coat=0.30),
        "servo_black": make_mat("S2000ML black case", srgb("#1e2126"), rough=0.45, coat=0.12),
        "alu": make_mat("Anodized aluminum", srgb("#c8cdd4"), rough=0.24, metal=0.95),
        "brass": make_mat("Spline gold/brass", srgb("#c9a24b"), rough=0.26, metal=0.95),
        "steel": make_mat("Stainless steel", srgb("#bfc4cc"), rough=0.24, metal=1.0),
        "dark_steel": make_mat("Black oxide steel", srgb("#353940"), rough=0.34, metal=0.90),
        "cam_body": make_mat("Webcam body", srgb("#22262c"), rough=0.40, coat=0.16),
        "cam_lens": make_mat("Camera lens", srgb("#080b10"), rough=0.08, coat=1.0),
        "cam_ring": make_mat("Lens ring", srgb("#c83828"), rough=0.34, metal=0.65),
        "pcb_dark": make_mat("ESP32-CAM PCB", srgb("#162921"), rough=0.42, coat=0.25),
        "rf_can": make_mat("ESP32 RF shield", srgb("#cfd4db"), rough=0.22, metal=0.96),
        "cable": make_mat("USB cable", srgb("#1c1e22"), rough=0.56),
        "bed": make_mat("K2 Plus Textured PEI", srgb("#2a2f36"), rough=0.58),
        "bed_grid": make_mat("PEI grid lines", srgb("#48505c"), rough=0.50),
        "floor": make_mat("Studio floor", srgb("#dde3ea"), rough=0.72),
    }

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_start = 0.005
    cam.data.clip_end = 15.0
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
    add_area_light("key", t + Vector((-0.45, -0.58, 0.72)) * scale, t, 0.55 * scale, 19.0 * (scale ** 2))
    add_area_light("fill", t + Vector((0.62, -0.25, 0.42)) * scale, t, 0.78 * scale, 8.5 * (scale ** 2))
    add_area_light("rim", t + Vector((0.12, 0.68, 0.52)) * scale, t, 0.52 * scale, 11.5 * (scale ** 2))


def orbit(cam, target, az_deg, el_deg, dist, lens=55.0):
    az, el = math.radians(az_deg), math.radians(el_deg)
    t = Vector(target)
    loc = t + dist * Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
    cam.location = loc
    cam.rotation_euler = (t - loc).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens


def import_stl(path, material, loc_mm=(0, 0, 0), rot_deg=(0, 0, 0), parent=None, smooth=True):
    bpy.ops.wm.stl_import(filepath=path, global_scale=MM)
    o = bpy.context.selected_objects[0]
    o.data.materials.clear()
    o.data.materials.append(material)
    o.location = Vector(loc_mm) * MM
    o.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    if parent is not None:
        o.parent = parent
    if smooth:
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(32))
        except Exception:
            pass
    return o


def add_floor(z_mm=-0.2, size_m=8.0, mat=None):
    bpy.ops.mesh.primitive_plane_add(size=size_m, location=(0, 0, z_mm * MM))
    o = bpy.context.active_object
    o.data.materials.append(mat)
    return o


def add_s2000ml(mats, loc_mm=(0, 0, 0), rot_deg=(0, 0, 0), with_horn=True, horn_z_extra_mm=0.0, parent=None):
    """Multi-material Surpass Hobby S2000ML servo (crimson-red aluminum heatsink + matte-black caps + brass spline)."""
    root = bpy.data.objects.new("s2000ml", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(loc_mm) * MM
    root.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    if parent is not None:
        root.parent = parent
    import_stl(os.path.join(WORK, "servo_red.stl"), mats["servo_red"], parent=root)
    import_stl(os.path.join(WORK, "servo_black.stl"), mats["servo_black"], parent=root)
    import_stl(os.path.join(WORK, "servo_metal.stl"), mats["brass"], parent=root)
    if with_horn:
        import_stl(os.path.join(WORK, "servo_horn.stl"), mats["alu"], loc_mm=(0, 0, horn_z_extra_mm), parent=root)
    return root


def add_webcam_on_tip(mats, parent):
    """Stylized USB webcam seated on tip deck (normal = +Z_boom, lens looking along +X_boom)."""
    z_top = P.HYPER_Z_TIP_SEAT + P.TIP_HEAD["deck_t"]
    cx = P.TIP_HEAD["tripod_cx"]
    root = bpy.data.objects.new("webcam_tip", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector((cx, 0.0, z_top)) * MM
    root.parent = parent

    def pbox(c, sz, mat):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=Vector(c) * MM)
        o = bpy.context.active_object
        o.scale = Vector(sz) * MM
        o.data.materials.append(mat)
        o.parent = root
        return o

    def pcyl(c, r, h, mat, rot_y=90.0):
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=r * MM, depth=h * MM, location=Vector(c) * MM)
        o = bpy.context.active_object
        o.rotation_euler = Euler((0.0, math.radians(rot_y), 0.0), "XYZ")
        o.data.materials.append(mat)
        o.parent = root
        return o

    pbox((0, 0, 5.0), (22.0, 24.0, 10.0), mats["cam_body"])
    pbox((2.0, 0, 21.0), (24.0, 56.0, 22.0), mats["cam_body"])
    pcyl((15.0, 0, 21.0), 8.8, 6.0, mats["cam_ring"])
    pcyl((17.8, 0, 21.0), 6.8, 2.5, mats["cam_lens"])
    # Knurled 1/4"-20 thumbscrew knob underneath deck inside Ø 31 mm open bay!
    pcyl((0.0, 0, -10.2), 9.0, 9.5, mats["dark_steel"], rot_y=0.0)
    return root


def add_esp32cam_on_tip(mats, parent):
    """AI-Thinker ESP32-CAM (27x40.5 mm) PCB + OV2640 lens seated inside tip front clip-on cradle."""
    th = P.TIP_HEAD
    z_top = P.HYPER_Z_TIP_SEAT + th["deck_t"]
    x_pcb = th["esp_back_x0"] + th["esp_back_t"] + th["esp_pcb_t"] / 2.0 + 0.3
    z_mid = z_top - th["esp_pcb_h"] / 2.0 - 0.5
    root = bpy.data.objects.new("esp32cam_tip", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector((x_pcb, 0.0, z_mid)) * MM
    root.parent = parent

    def pbox(c, sz, mat):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=Vector(c) * MM)
        o = bpy.context.active_object
        o.scale = Vector(sz) * MM
        o.data.materials.append(mat)
        o.parent = root
        return o

    # Dark green PCB
    pbox((0.0, 0.0, 0.0), (th["esp_pcb_t"], th["esp_pcb_w"], th["esp_pcb_h"]), mats["pcb_dark"])
    # OV2640 camera module square housing + lens barrel facing +X_boom
    pbox((2.5, 0.0, 4.0), (4.2, 8.2, 8.2), mats["cam_body"])
    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=3.4 * MM, depth=4.0 * MM, location=Vector((5.2, 0.0, 4.0)) * MM)
    lens = bpy.context.active_object
    lens.rotation_euler = Euler((0.0, math.radians(90.0), 0.0), "XYZ")
    lens.data.materials.append(mats["cam_lens"])
    lens.parent = root
    # MicroSD metal slot & bright flash LED
    pbox((1.5, 0.0, -11.5), (2.2, 13.5, 14.0), mats["rf_can"])
    return root


def add_cable_curve(pts_mm, material, radius_mm=1.8, parent=None):
    cu = bpy.data.curves.new("cable", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius_mm * MM
    cu.bevel_resolution = 4
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts_mm) - 1)
    for p, q in zip(sp.points, pts_mm):
        p.co = (q[0] * MM, q[1] * MM, q[2] * MM, 1.0)
    o = bpy.data.objects.new("cable", cu)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(material)
    if parent is not None:
        o.parent = parent
    return o


def add_full_arm(mats, origin_mm=(0, 0, 0), pan_deg=0.0, pitch_deg=45.0, camera="webcam", base_rot_z=0.0):
    """Build one complete assembled 2-DOF 50 cm hyperboloid camera arm at (pan_deg, pitch_deg)."""
    arm_root = bpy.data.objects.new(f"arm_{pan_deg}_{pitch_deg}", None)
    bpy.context.scene.collection.objects.link(arm_root)
    arm_root.location = Vector(origin_mm) * MM
    arm_root.rotation_euler = Euler((0.0, 0.0, math.radians(base_rot_z)), "XYZ")

    # 1. Rigid pan base + Pan Servo #1 (red S2000ML) + 25T alu horn
    import_stl(os.path.join(MECH, "cam_arm_base.stl"), mats["petg"], parent=arm_root)
    add_s2000ml(mats, loc_mm=(0, 0, P.BASE["flange_seat_z"]), with_horn=True, parent=arm_root)

    # 2. Rotating pan turret node
    turret_node = bpy.data.objects.new("turret_node", None)
    bpy.context.scene.collection.objects.link(turret_node)
    turret_node.location = Vector((0, 0, P.Z_TURRET_WORLD)) * MM
    turret_node.rotation_euler = Euler((0.0, 0.0, math.radians(pan_deg)), "XYZ")
    turret_node.parent = arm_root

    import_stl(os.path.join(MECH, "cam_arm_turret.stl"), mats["petg"], parent=turret_node)
    import_stl(os.path.join(WORK, "fast_m4_pivot_turret.stl"), mats["steel"], parent=turret_node)
    add_s2000ml(
        mats,
        loc_mm=(0.0, P.TURRET["act_y_out"] + P.SERVO["flange_t"], P.TURRET["pitch_z"]),
        rot_deg=(90.0, 0.0, 0.0),
        with_horn=True,
        parent=turret_node,
    )

    # 3. Pitching hyperboloid boom node (pivot at local (0, 0, pitch_z), rotated +(90 - pitch_deg) around +Y)
    boom_node = bpy.data.objects.new("boom_node", None)
    bpy.context.scene.collection.objects.link(boom_node)
    boom_node.location = Vector((0.0, 0.0, P.TURRET["pitch_z"])) * MM
    boom_node.rotation_euler = Euler((0.0, math.radians(90.0 - pitch_deg), 0.0), "XYZ")
    boom_node.parent = turret_node

    import_stl(os.path.join(WORK, "root_local.stl"), mats["petg"], parent=boom_node)
    import_stl(os.path.join(WORK, "cf_rods_local.stl"), mats["carbon"], parent=boom_node)
    for idx in (1, 2, 3):
        z_lo = P.HYPER_RING_ZS[idx - 1] - P.RING["height"] / 2.0
        import_stl(os.path.join(MECH, f"cam_arm_hyper_ring_{idx}.stl"), mats["petg_ring"],
                   loc_mm=(0, 0, z_lo), parent=boom_node)
    import_stl(os.path.join(WORK, "tip_local.stl"), mats["petg"], parent=boom_node)

    # Central routed USB/power cable passing cleanly down the axis of the 3-rod hyperboloid lattice!
    add_cable_curve([
        (-22.0, 0.0, 18.0),
        (0.0, 0.0, 34.0),
        (0.0, 0.0, P.HYPER_RING_ZS[0]),
        (0.0, 0.0, P.HYPER_RING_ZS[1]),
        (0.0, 0.0, P.HYPER_RING_ZS[2]),
        (-4.0, 0.0, P.HYPER_Z_TIP_SEAT - 10.0),
        (-22.0, 0.0, P.HYPER_Z_TIP_SEAT + 4.0),
    ], mats["cable"], radius_mm=1.5, parent=boom_node)

    if camera == "webcam":
        add_webcam_on_tip(mats, boom_node)
    elif camera == "esp32":
        add_esp32cam_on_tip(mats, boom_node)
    elif camera == "both":
        add_webcam_on_tip(mats, boom_node)
        add_esp32cam_on_tip(mats, boom_node)

    return arm_root


# ==============================================================================
# SHOT 1: Full Studio Hero — Side-by-Side Home (0°, 45°) & Overhead (25°, 75°) Poses
def render_hero():
    scene, cam, mats, gpu = reset_scene()
    print("Cycles device:", gpu or "CPU", "| Rendering hyper_arm_hero.png...")
    add_floor(-0.2, 16.0, mats["floor"])

    # Left: Home preset (pan = -10 deg, pitch = 45 deg) with USB webcam on 1/4"-20 deck
    add_full_arm(mats, origin_mm=(-210.0, 25.0, 0.0), pan_deg=-10.0, pitch_deg=45.0, camera="webcam", base_rot_z=0.0)
    # Right: Overhead preset (pan = +25 deg, pitch = 78 deg) with AI-Thinker ESP32-CAM in front cradle (zero overlap!)
    add_full_arm(mats, origin_mm=(235.0, -45.0, 0.0), pan_deg=25.0, pitch_deg=78.0, camera="esp32", base_rot_z=0.0)

    tgt = (65.0 * MM, -10.0 * MM, 315.0 * MM)
    add_studio_lights(tgt, scale=2.1)
    orbit(cam, tgt, az_deg=-74.0, el_deg=14.0, dist=1.52, lens=50.0)
    scene.render.filepath = os.path.join(OUT, "hyper_arm_hero.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 2: Exploded View of 2-DOF Base, Red S2000ML Pan/Pitch Servos, 25T Discs, M4 Pivot & Root Hub
def render_exploded_base():
    scene, cam, mats, _ = reset_scene()
    print("Rendering hyper_arm_exploded_base.png...")
    add_floor(-0.2, 10.0, mats["floor"])

    # Base resting on studio floor Z = 0
    import_stl(os.path.join(MECH, "cam_arm_base.stl"), mats["petg"], (0, 0, 0))
    # Pan Servo #1 exploded cleanly upward (+18 mm above seated flange height) + 25T alu disc (+12 mm higher)
    add_s2000ml(mats, loc_mm=(0, 0, P.BASE["flange_seat_z"] + 18.0), with_horn=True, horn_z_extra_mm=12.0)

    # Turret exploded cleanly above Pan Servo #1 (Z = 88 mm)
    z_tu = 88.0
    import_stl(os.path.join(MECH, "cam_arm_turret.stl"), mats["petg"], (0, 0, z_tu))
    # Pitch Servo #2 exploded out along +Y (+22 mm) with 25T alu disc floating inward toward hub
    add_s2000ml(
        mats,
        loc_mm=(0.0, P.TURRET["act_y_out"] + P.SERVO["flange_t"] + 22.0, z_tu + P.TURRET["pitch_z"]),
        rot_deg=(90.0, 0.0, 0.0),
        with_horn=True,
        horn_z_extra_mm=13.0,
    )
    # Stainless steel M4 x 55 passive pivot bolt exploded outward along -Y (-22 mm)
    import_stl(os.path.join(WORK, "fast_m4_pivot_turret.stl"), mats["steel"], (0.0, -22.0, z_tu))

    # Hyperboloid root hub exploded upward above pitch clevis (+34 mm) with 3 angled CF rod stubs emerging!
    z_rt = z_tu + P.TURRET["pitch_z"] + 34.0
    rt_node = bpy.data.objects.new("exploded_root", None)
    bpy.context.scene.collection.objects.link(rt_node)
    rt_node.location = Vector((0.0, 0.0, z_rt)) * MM
    import_stl(os.path.join(WORK, "root_local.stl"), mats["petg"], parent=rt_node)

    # Add 3 short 75 mm straight CF rod stubs emerging along exact 4.79-deg tilted hyperboloid vectors!
    for i in range(P.ROD_QTY):
        p0, _p1, u = P.hyper_rod_endpoints(i)
        stub_len = 75.0
        mid = Vector(p0) + Vector(u) * (stub_len / 2.0 + 18.0)  # exploded +18 mm up out of root sockets!
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=(P.ROD_D / 2.0) * MM, depth=stub_len * MM, location=mid * MM)
        rod = bpy.context.active_object
        rod.rotation_euler = Vector(u).to_track_quat("Z", "X").to_euler()
        rod.data.materials.append(mats["carbon"])
        rod.parent = rt_node

    tgt = (0.0, 8.0 * MM, 138.0 * MM)
    add_studio_lights(tgt, scale=1.05)
    orbit(cam, tgt, az_deg=-36.0, el_deg=18.0, dist=0.68, lens=50.0)
    scene.render.filepath = os.path.join(OUT, "hyper_arm_exploded_base.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 3: Macro Close-Up of Twisted 3-Rod Ruled-Hyperboloid Waist, Rings 1/2/3 & Universal Tip Head
def render_lattice_closeup():
    scene, cam, mats, _ = reset_scene()
    print("Rendering hyper_arm_lattice_closeup.png...")
    add_floor(-40.0, 12.0, mats["floor"])

    # Display the 50 cm hyperboloid boom resting diagonally at 28 deg elevation for a razor-sharp macro close-up
    # showcasing the hourglass waist (R=11.6 mm), 120-deg twist of straight rods, rings 1/2/3, cable, and tip head!
    boom_node = bpy.data.objects.new("macro_boom", None)
    bpy.context.scene.collection.objects.link(boom_node)
    boom_node.location = Vector((-160.0, 0.0, 20.0)) * MM
    boom_node.rotation_euler = Euler((0.0, math.radians(66.0), math.radians(-10.0)), "XYZ")

    import_stl(os.path.join(WORK, "root_local.stl"), mats["petg"], parent=boom_node)
    import_stl(os.path.join(WORK, "cf_rods_local.stl"), mats["carbon"], parent=boom_node)
    for idx in (1, 2, 3):
        z_lo = P.HYPER_RING_ZS[idx - 1] - P.RING["height"] / 2.0
        import_stl(os.path.join(MECH, f"cam_arm_hyper_ring_{idx}.stl"), mats["petg_ring"],
                   loc_mm=(0, 0, z_lo), parent=boom_node)
    import_stl(os.path.join(WORK, "tip_local.stl"), mats["petg"], parent=boom_node)
    add_esp32cam_on_tip(mats, boom_node)
    add_cable_curve([
        (0.0, 0.0, 36.0),
        (0.0, 0.0, P.HYPER_RING_ZS[0]),
        (0.0, 0.0, P.HYPER_RING_ZS[1]),
        (0.0, 0.0, P.HYPER_RING_ZS[2]),
        (-4.0, 0.0, P.HYPER_Z_TIP_SEAT - 8.0),
    ], mats["cable"], radius_mm=1.4, parent=boom_node)

    # Aim right across Rings 1 -> 2 (waist) -> 3 -> complete Universal Tip Camera Head + ESP32-CAM!
    tgt = (165.0 * MM, -40.0 * MM, 155.0 * MM)
    add_studio_lights(tgt, scale=1.15)
    orbit(cam, tgt, az_deg=-64.0, el_deg=21.0, dist=0.72, lens=55.0)
    scene.render.filepath = os.path.join(OUT, "hyper_arm_lattice_closeup.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 4: All 8 Zero-Support PETG Parts on a 350 x 350 mm Creality K2 Plus Textured PEI Bed
def render_print_layout():
    scene, cam, mats, _ = reset_scene()
    print("Rendering hyper_arm_print_layout.png...")

    # Creality K2 Plus 350 x 350 mm Textured PEI build plate
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, -2.0 * MM))
    bed = bpy.context.active_object
    bed.scale = (350.0 * MM, 350.0 * MM, 4.0 * MM)
    bed.data.materials.append(mats["bed"])

    # Subtle 50 mm PEI bed grid lines on Z = 0.05 mm
    for g in range(-150, 151, 50):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(g * MM, 0, 0.04 * MM))
        lx = bpy.context.active_object
        lx.scale = (0.6 * MM, 346.0 * MM, 0.08 * MM)
        lx.data.materials.append(mats["bed_grid"])
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, g * MM, 0.04 * MM))
        ly = bpy.context.active_object
        ly.scale = (346.0 * MM, 0.6 * MM, 0.08 * MM)
        ly.data.materials.append(mats["bed_grid"])

    # Arrange all 8 zero-support PETG parts cleanly in the center of the 350x350 K2 Plus plate (zero overlap!)
    import_stl(os.path.join(MECH, "cam_arm_base.stl"), mats["petg"], (-68, 66, 0))
    import_stl(os.path.join(MECH, "cam_arm_turret.stl"), mats["petg"], (44, 62, 0))
    import_stl(os.path.join(MECH, "cam_arm_hyper_root.stl"), mats["petg"], (-62, -38, 0))
    import_stl(os.path.join(MECH, "cam_arm_hyper_tip.stl"), mats["petg"], (48, -42, 0))
    import_stl(os.path.join(MECH, "cam_arm_hyper_ring_1.stl"), mats["petg_ring"], (122, 46, 0))
    import_stl(os.path.join(MECH, "cam_arm_hyper_ring_2.stl"), mats["petg_ring"], (122, -14, 0))
    import_stl(os.path.join(MECH, "cam_arm_hyper_ring_3.stl"), mats["petg_ring"], (122, -68, 0))
    import_stl(os.path.join(MECH, "cam_arm_rod_fit_gauge.stl"), mats["petg_ring"], (-42, -112, 0))

    tgt = (18.0 * MM, -6.0 * MM, 20.0 * MM)
    add_studio_lights(tgt, scale=1.10)
    orbit(cam, tgt, az_deg=-72.0, el_deg=44.0, dist=0.58, lens=50.0)
    scene.render.filepath = os.path.join(OUT, "hyper_arm_print_layout.png")
    bpy.ops.render.render(write_still=True)


def main():
    render_hero()
    render_exploded_base()
    render_lattice_closeup()
    render_print_layout()
    print("All 4 studio renders complete!")


main()
