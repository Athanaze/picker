"""Blender Cycles studio renderer for the 3K carbon-fiber elevated rover cage.

Run headless:
    blender -b --factory-startup -P render_cage.py -- \
        --mech <rover_cage dir> --work <work dir> --out <media dir> \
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
CAM_MAST = os.path.normpath(os.path.join(MECH, "..", "camera_mast"))
SO101_DIR = os.environ.get(
    "SO101_DIR",
    os.path.normpath(os.path.join(MECH, "..", "..", "..", "simulator", "public", "assets", "cad", "so101")),
)
SAMPLES = int(A.get("samples", "64"))
RES = [int(v) for v in A.get("res", "1600x1200").split("x")]
MM = 0.001

os.makedirs(OUT, exist_ok=True)


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[k:k + 2], 16) / 255.0 for k in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c)


def make_mat(name, rgb, rough=0.4, metal=0.0, coat=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
    if "Alpha" in b.inputs and alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
    return m


def make_carbon_mat():
    """Procedural 3K twill carbon-fiber shader (matching camera_mast studio style)."""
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
    bg.inputs["Strength"].default_value = 0.30

    mats = {
        "petg": make_mat("PETG orange", srgb("#d95b16"), rough=0.36, coat=0.25),
        "petg_dark": make_mat("PETG charcoal", srgb("#2e343d"), rough=0.38, coat=0.20),
        "petg_slate": make_mat("PETG slate", srgb("#434c59"), rough=0.40, coat=0.18),
        "carbon": make_carbon_mat(),
        "steel": make_mat("steel", srgb("#c0c4ca"), rough=0.26, metal=1.0),
        "dark_steel": make_mat("dark steel", srgb("#3c4046"), rough=0.35, metal=0.9),
        "so101": make_mat("SO-101 black PLA", srgb("#242830"), rough=0.52, coat=0.10),
        "servo": make_mat("STS3215 servo", srgb("#16181c"), rough=0.40, coat=0.20),
        "pcb": make_mat("ESP32/Waveshare PCB", srgb("#1e5b3a"), rough=0.42, coat=0.25),
        "buggy_body": make_mat("Absima chassis", srgb("#3a404a"), rough=0.55, metal=0.25),
        "buggy_alloy": make_mat("Absima aluminum", srgb("#9aa2ad"), rough=0.32, metal=0.85),
        "tire": make_mat("RC rubber tire", srgb("#1a1c20"), rough=0.85),
        "rim": make_mat("RC wheel rim", srgb("#d8dce2"), rough=0.35, coat=0.2),
        "cam_body": make_mat("webcam body", srgb("#23262c"), rough=0.42, coat=0.15),
        "cam_lens": make_mat("lens", srgb("#0a0d12"), rough=0.10, coat=1.0),
        "cam_ring": make_mat("lens ring", srgb("#c73a2b"), rough=0.35, metal=0.6),
        "bed": make_mat("PEI bed", srgb("#31353c"), rough=0.55),
        "bed_frame": make_mat("PEI outline", srgb("#6a7380"), rough=0.45),
        "floor": make_mat("studio floor", srgb("#dde2e8"), rough=0.72),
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
    add_area_light("key", t + Vector((-0.55, -0.60, 0.75)) * scale, t, 0.60 * scale, 28.0 * (scale ** 2))
    add_area_light("fill", t + Vector((0.65, -0.30, 0.45)) * scale, t, 0.80 * scale, 12.0 * (scale ** 2))
    add_area_light("rim", t + Vector((0.20, 0.70, 0.55)) * scale, t, 0.55 * scale, 16.0 * (scale ** 2))


def orbit(cam, target, az_deg, el_deg, dist, lens=52.0):
    az, el = math.radians(az_deg), math.radians(el_deg)
    t = Vector(target)
    loc = t + dist * Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
    cam.location = loc
    cam.rotation_euler = (t - loc).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens


def import_stl(path, material, loc_mm=(0, 0, 0), rot_deg=(0, 0, 0), scale=MM, smooth=True):
    bpy.ops.wm.stl_import(filepath=path, global_scale=scale)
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


def add_box(c_mm, sz_mm, mat, rot_deg=(0, 0, 0), parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=Vector(c_mm) * MM)
    o = bpy.context.active_object
    o.scale = Vector(sz_mm) * MM
    o.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def add_cyl(c_mm, r_mm, h_mm, mat, rot_deg=(0, 0, 0), verts=40, parent=None):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r_mm * MM, depth=h_mm * MM, location=Vector(c_mm) * MM)
    o = bpy.context.active_object
    o.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    o.data.materials.append(mat)
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
    except Exception:
        pass
    if parent:
        o.parent = parent
    return o


def add_floor(z_mm=-0.2, size_m=12.0, mat=None):
    bpy.ops.mesh.primitive_plane_add(size=size_m, location=(0, 0, z_mm * MM))
    o = bpy.context.active_object
    o.data.materials.append(mat)
    return o


def add_buggy_standin(mats, z_deck_mm=0.0):
    """Stylized Absima 'Hot Shot' 1:10 4WD RC buggy reference chassis underneath cage_bottom_deck.
    Ground plane at z = z_deck_mm - 100.0 mm; wheelbase 280 mm, outer wheel width 256 mm, Ø85 mm tires!"""
    z_gnd = z_deck_mm - P.BUGGY_DECK_HEIGHT_MM   # -100.0 mm
    z_axle = z_gnd + 42.5                        # -57.5 mm (Ø85 mm tires resting cleanly on floor)
    root = bpy.data.objects.new("absima_buggy", None)
    bpy.context.scene.collection.objects.link(root)

    # Lower tub chassis + front/rear shock towers + upper deck standoffs meeting z_deck_mm
    add_box((0, 0, z_axle - 6.0), (275, 118, 18), mats["buggy_body"], parent=root)
    add_box((0, 0, z_axle + 14.0), (220, 96, 26), mats["buggy_body"], parent=root)
    # 4 aluminum standoffs joining upper chassis deck to cage_bottom_deck underside
    for sx in (-60, 60):
        for sy in (-32, 32):
            add_cyl((sx, sy, (z_axle + 26.0 + z_deck_mm) / 2.0), 4.5, z_deck_mm - (z_axle + 26.0),
                    mats["buggy_alloy"], parent=root)
    # Front & rear bumpers
    add_box((175, 0, z_axle - 8.0), (28, 128, 12), mats["buggy_body"], parent=root)
    add_box((-175, 0, z_axle - 8.0), (28, 128, 12), mats["buggy_body"], parent=root)

    # 4 suspension A-arms + shock struts + Ø85 x 38 mm tires (outer track = 256 mm -> center at Y = +/-109 mm)
    for fx in (-140.0, +140.0):
        for fy in (-1.0, +1.0):
            # Lower & upper A-arm links
            add_box((fx, fy * 68.0, z_axle - 6.0), (26, 62, 7), mats["buggy_body"], parent=root)
            # Angled shock strut
            add_cyl((fx, fy * 62.0, z_axle + 16.0), 5.0, 44.0, mats["buggy_alloy"],
                    rot_deg=(fy * -26.0, 0, 0), parent=root)
            # Wheel tire + rim (cylinder axis along Y -> rotate X by 90 deg)
            add_cyl((fx, fy * 109.0, z_axle), 42.5, 38.0, mats["tire"], rot_deg=(90, 0, 0), parent=root)
            add_cyl((fx, fy * 109.0, z_axle), 25.0, 39.2, mats["rim"], rot_deg=(90, 0, 0), parent=root)
            add_cyl((fx, fy * 109.0, z_axle), 7.5, 40.5, mats["dark_steel"], rot_deg=(90, 0, 0), parent=root)
    return root, z_gnd


def add_so101_standin(mats, yaw_deg=0.0):
    """Official SO-101 base_so101_v2.stl + turret & simplified articulated arm silhouette on cage_top_deck!"""
    root = bpy.data.objects.new("so101_arm", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector((P.SO101_CENTER_X, P.SO101_CENTER_Y, P.Z_TOP_DECK_TOP)) * MM
    root.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")

    base_stl = os.path.join(SO101_DIR, "base_so101_v2.stl")
    if os.path.exists(base_stl):
        bpy.ops.wm.stl_import(filepath=base_stl, global_scale=1.0)
        ob = bpy.context.selected_objects[0]
        ob.data.materials.clear()
        ob.data.materials.append(mats["so101"])
        # Exact URDF extrinsic XYZ (roll=pi/2, pitch=0, yaw=pi/2) -> Blender matrix Rz(pi/2) @ Rx(pi/2)
        M_urdf = Euler((0.0, 0.0, math.pi / 2.0), "XYZ").to_matrix().to_4x4() @ \
                 Euler((math.pi / 2.0, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
        ob.matrix_basis = Matrix.Translation(Vector((-27.505, 0.0, 0.0)) * MM) @ M_urdf
        ob.parent = root
    else:
        add_box((0, 0, 8.5), (87, 110, 17), mats["so101"], parent=root)

    # Stylized SO-101 STS3215 turret, Waveshare PCB, upper arm, forearm & Amazing Hand silhouette
    # Shoulder pan axis sits at local X = +38.84 - 21.14 = +17.70 mm, turret core at X = +5.2 mm!
    px = 17.7
    add_box((px - 10.0, 0, 44.0), (42, 34, 46), mats["servo"], parent=root)
    add_box((px - 44.0, 0, 46.0), (4, 42, 36), mats["pcb"], parent=root)
    # Shoulder bracket + upper arm rising forward/up
    add_box((px + 2.0, 0, 88.0), (34, 44, 44), mats["so101"], parent=root)
    add_box((px + 20.0, 0, 152.0), (26, 28, 116), mats["so101"], rot_deg=(0, 18.0, 0), parent=root)
    # Elbow servo + forearm reaching outward
    add_cyl((px + 40.0, 0, 206.0), 17.0, 34.0, mats["servo"], rot_deg=(90, 0, 0), parent=root)
    add_box((px + 92.0, 0, 218.0), (118, 24, 24), mats["so101"], rot_deg=(0, -12.0, 0), parent=root)
    # Wrist & Amazing Hand palm stand-in
    add_box((px + 160.0, 0, 226.0), (38, 46, 36), mats["servo"], parent=root)
    for fy in (-14, 0, 14):
        add_box((px + 194.0, fy, 228.0), (42, 9, 9), mats["petg_slate"], parent=root)
    add_box((px + 186.0, -18, 214.0), (32, 9, 9), mats["petg_slate"], rot_deg=(0, 28, 0), parent=root)
    return root


def add_esp32_cam_standins(mats):
    """Compact front & rear AI-Thinker ESP32-CAM (OV2640) stand-ins on cage_bottom_deck corridor tabs."""
    for sx in (-1.0, 1.0):
        x_pos = sx * 105.0
        add_box((x_pos, 0, 19.0), (6.0, 27.0, 26.0), mats["pcb"])
        add_cyl((x_pos + sx * 5.0, 0, 21.0), 4.2, 6.0, mats["cam_body"], rot_deg=(0, 90, 0))
        add_cyl((x_pos + sx * 8.2, 0, 21.0), 2.8, 1.5, mats["cam_lens"], rot_deg=(0, 90, 0))


def add_webcam_standin(loc_mm, pitch_deg, mats, yaw_deg=0.0):
    root = bpy.data.objects.new("webcam", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(loc_mm) * MM
    root.rotation_euler = Euler((0.0, math.radians(pitch_deg), math.radians(yaw_deg)), "XYZ")
    add_box((0, 0, 5.0), (24.0, 26.0, 10.0), mats["cam_body"], parent=root)
    add_box((2.0, 0, 22.0), (26.0, 62.0, 24.0), mats["cam_body"], parent=root)
    add_cyl((16.5, 0, 22.0), 9.5, 7.0, mats["cam_ring"], rot_deg=(0, 90, 0), parent=root)
    add_cyl((19.5, 0, 22.0), 7.5, 3.0, mats["cam_lens"], rot_deg=(0, 90, 0), parent=root)
    add_cyl((0.0, 0, -10.5), 9.0, 10.0, mats["dark_steel"], parent=root)
    return root


def load_full_cage(mats, with_mast=True, with_rear_diag=True):
    """Import all assembly-frame rover cage parts & carbon tubes into the active scene."""
    import_stl(os.path.join(MECH, "cage_bottom_deck.stl"), mats["petg_dark"])
    import_stl(os.path.join(WORK, "asm_top_deck.stl"), mats["petg_dark"])

    for tag in ("FL", "RL", "RR", "FR"):
        import_stl(os.path.join(WORK, f"asm_foot_{tag}.stl"), mats["petg"])
        import_stl(os.path.join(WORK, f"asm_top_{tag}.stl"), mats["petg"])
        import_stl(os.path.join(WORK, f"asm_pillar_{tag}.stl"), mats["carbon"])

    for nm, mat in (
        ("asm_clevis_l_bot", mats["petg"]), ("asm_clevis_l_top", mats["petg"]), ("asm_diag_tube_l", mats["carbon"]),
        ("asm_clevis_r_bot", mats["petg"]), ("asm_clevis_r_top", mats["petg"]), ("asm_diag_tube_r", mats["carbon"]),
        ("asm_diag_clip_FL", mats["petg"]), ("asm_diag_clip_FR", mats["petg"]),
    ):
        import_stl(os.path.join(WORK, nm + ".stl"), mat)

    if with_rear_diag:
        for nm, mat in (
            ("asm_clevis_rear_bot", mats["petg"]),
            ("asm_clevis_rear_top", mats["petg"]),
            ("asm_diag_tube_rear", mats["carbon"]),
        ):
            import_stl(os.path.join(WORK, nm + ".stl"), mat)

    if with_mast:
        import_stl(os.path.join(WORK, "asm_mast_t1.stl"), mats["carbon"])
        import_stl(os.path.join(WORK, "asm_mast_t2.stl"), mats["carbon"])
        mast_z0 = P.BOTTOM_DECK_T + P.CF_MAST_BASE_SEAT_Z
        z_coup = mast_z0 + P.TUBE_LEN - P.CF_MAST_COUPLER_ENGAGE
        z_head = 815.0 - 20.0
        for fname, tz, rz in (
            ("cf_mast_base.stl", P.BOTTOM_DECK_T, 0.0),
            ("cf_mast_coupler.stl", z_coup, 180.0),
            ("cf_mast_camera_head.stl", z_head, 0.0),
            ("cf_mast_cable_clip.stl", 410.0, 0.0),
            ("cf_mast_cable_clip.stl", 650.0, 0.0),
        ):
            fp = os.path.join(CAM_MAST, fname)
            if os.path.exists(fp):
                import_stl(fp, mats["petg"], (P.MAST_X, P.MAST_Y, tz), (0, 0, rz))
        # Webcam on rigid 48.4 deg camera head aimed forward across the SO-101 arm!
        pitch = math.radians(48.43)
        slope_L = 40.0 / math.sin(pitch)
        cx = P.MAST_X + 20.0 + (slope_L / 2.0) * math.cos(pitch)
        cz = z_head + 40.0 - (slope_L / 2.0) * math.sin(pitch)
        add_webcam_standin((cx, P.MAST_Y, cz), 48.43, mats, yaw_deg=0.0)


# ==============================================================================
# SHOT 1: Full Rover Cage + Absima Hot Shot Buggy + SO-101 Arm + Dual-Braced 2-Tube Camera Mast
def render_assembly_hero():
    scene, cam, mats, gpu = reset_scene()
    print("Cycles device:", gpu or "CPU", "| Rendering cage_assembly_hero.png...")
    _, z_gnd = add_buggy_standin(mats, z_deck_mm=0.0)
    add_floor(z_gnd - 0.3, 20.0, mats["floor"])
    load_full_cage(mats, with_mast=True, with_rear_diag=True)
    add_so101_standin(mats, yaw_deg=0.0)     # facing forward (+X) cleanly clear of rear mast in 3/4 view!
    add_esp32_cam_standins(mats)

    tgt = (25.0 * MM, 0.0, 0.46)
    add_studio_lights(tgt, scale=2.8)
    orbit(cam, tgt, az_deg=-42.0, el_deg=14.0, dist=2.35, lens=50.0)
    scene.render.filepath = os.path.join(OUT, "cage_assembly_hero.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 2: Close-Up Studio Hero of the Elevated Carbon-Fiber Cage (Detail View)
def render_cage_closeup():
    scene, cam, mats, _ = reset_scene()
    print("Rendering cage_detail_closeup.png...")
    add_floor(-0.3, 12.0, mats["floor"])
    load_full_cage(mats, with_mast=False, with_rear_diag=True)
    # Add short lower mast section through both cf_mast_base and cage_top_deck collar to show dual-point bracing!
    add_cyl((P.MAST_X, P.MAST_Y, 195.0), P.TUBE_OD / 2.0, 362.0, mats["carbon"])
    fp = os.path.join(CAM_MAST, "cf_mast_base.stl")
    if os.path.exists(fp):
        import_stl(fp, mats["petg"], (P.MAST_X, P.MAST_Y, P.BOTTOM_DECK_T))

    tgt = (0.0, 0.0, 0.135)
    add_studio_lights(tgt, scale=1.2)
    orbit(cam, tgt, az_deg=-42.0, el_deg=23.0, dist=0.79, lens=52.0)
    scene.render.filepath = os.path.join(OUT, "cage_detail_closeup.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 3: Exploded Corner Clamp + Diagonal CF Strut Joint & Top-Deck Underside Detail
def render_exploded_detail():
    scene, cam, mats, _ = reset_scene()
    print("Rendering cage_exploded_detail.png...")
    add_floor(-0.3, 12.0, mats["floor"])

    # Left: Exploded corner foot + vertical CF stub + diagonal CF strut clevis + M3 hardware + diag clip
    lx = -132.0
    ly = 18.0
    import_stl(os.path.join(MECH, "cage_corner_foot.stl"), mats["petg"], (lx, ly, 0))
    # Exploded vertical CF tube stub above corner foot
    add_cyl((lx, ly, 96.0), P.TUBE_OD / 2.0, 72.0, mats["carbon"])
    # Exploded diag clip higher up the same vertical tube
    import_stl(os.path.join(MECH, "cage_diag_brace_clip.stl"), mats["petg"], (lx, ly, 144.0), (0, 0, 45.0))
    # Exploded M3 screws & nuts clearly outside both +45 deg pinch ears!
    import_stl(os.path.join(WORK, "fast_foot_screws.stl"), mats["steel"], (lx - 18.0, ly + 18.0, 0))
    import_stl(os.path.join(WORK, "fast_foot_nuts.stl"), mats["steel"], (lx + 20.0, ly - 20.0, 0))

    # Exploded diagonal clevis + diagonal CF tube stub offset cleanly from the -X lug!
    cx_off = lx - 48.0
    cz_off = 32.0
    import_stl(os.path.join(MECH, "cage_tube_clevis.stl"), mats["petg"], (cx_off, ly, cz_off), (0, -55.0, 0))
    th = math.radians(55.0)
    ux, uz = -math.sin(th), math.cos(th)
    add_cyl((cx_off + 72.0 * ux, ly, cz_off + 72.0 * uz), P.TUBE_OD / 2.0, 75.0, mats["carbon"], rot_deg=(0, -55.0, 0))
    import_stl(os.path.join(WORK, "fast_clevis_screws.stl"), mats["steel"], (cx_off, ly + 18.0, cz_off), (0, -55.0, 0))
    import_stl(os.path.join(WORK, "fast_clevis_nuts.stl"), mats["steel"], (cx_off, ly - 18.0, cz_off), (0, -55.0, 0))

    # Front-left: inverted cage_corner_top (zero overlap — >35 mm clear of top_deck!) showing captive hex traps!
    import_stl(os.path.join(MECH, "cage_corner_top.stl"), mats["petg"], (-92.0, -74.0, 0.0), (0, 0, -20.0))

    # Right: cage_top_deck sitting INVERTED (exact zero-support print orientation!) showing ribs,
    # 4-way SO-101 M4 arc-slots, and integrated 38 mm rear camera mast pinch collar!
    import_stl(os.path.join(MECH, "cage_top_deck.stl"), mats["petg_dark"], (82.0, 6.0, 0.0), (0, 0, -12.0))

    tgt = (-12.0 * MM, -4.0 * MM, 46.0 * MM)
    add_studio_lights(tgt, scale=1.3)
    orbit(cam, tgt, az_deg=-60.0, el_deg=32.0, dist=0.74, lens=52.0)
    scene.render.filepath = os.path.join(OUT, "cage_exploded_detail.png")
    bpy.ops.render.render(write_still=True)


# ==============================================================================
# SHOT 4: Complete Zero-Support PETG Print Bed Layout (3 x 250x210 mm PEI plates!)
def render_print_layout():
    scene, cam, mats, _ = reset_scene()
    print("Rendering cage_print_layout.png...")
    add_floor(-4.5, 16.0, mats["floor"])

    # 3 standard 250 x 210 mm PEI plates arranged side-by-side (proves BOTH 250x210 & 350x350 compatibility!)
    plate_xs = (-270.0, 0.0, +270.0)
    for px in plate_xs:
        add_box((px, 0.0, -2.0), (250.0, 210.0, 4.0), mats["bed"])
        add_box((px, 106.0, -1.8), (254.0, 2.0, 4.2), mats["bed_frame"])
        add_box((px, -106.0, -1.8), (254.0, 2.0, 4.2), mats["bed_frame"])
        add_box((px - 126.0, 0.0, -1.8), (2.0, 214.0, 4.2), mats["bed_frame"])
        add_box((px + 126.0, 0.0, -1.8), (2.0, 214.0, 4.2), mats["bed_frame"])

    # Plate 1 (Left): cage_top_deck (220 x 190 mm, inverted — smooth top face on PEI!)
    import_stl(os.path.join(MECH, "cage_top_deck.stl"), mats["petg_dark"], (plate_xs[0], 0.0, 0.0))

    # Plate 2 (Center): cage_bottom_deck (224 x 160 mm, flat!)
    import_stl(os.path.join(MECH, "cage_bottom_deck.stl"), mats["petg_dark"], (plate_xs[1], 0.0, 0.0))

    # Plate 3 (Right): ALL 18 corner & truss clamp parts on ONE 250 x 210 mm plate (generous margins)!
    p3 = plate_xs[2]
    # Back row: 4 x cage_corner_foot
    for ox in (-84.0, -28.0, +28.0, +84.0):
        import_stl(os.path.join(MECH, "cage_corner_foot.stl"), mats["petg"], (p3 + ox, +70.0, 0.0))
    # Row 2: 4 x cage_corner_top (inverted)
    for ox in (-84.0, -28.0, +28.0, +84.0):
        import_stl(os.path.join(MECH, "cage_corner_top.stl"), mats["petg"], (p3 + ox, +12.0, 0.0))
    # Row 3: 6 x cage_tube_clevis (left + right + rear diagonal CF struts!)
    for ox in (-95.0, -57.0, -19.0, +19.0, +57.0, +95.0):
        import_stl(os.path.join(MECH, "cage_tube_clevis.stl"), mats["petg"], (p3 + ox, -42.0, 0.0))
    # Front row: 4 x cage_diag_brace_clip (centered symmetrically inside bed!)
    for ox in (-82.0, -28.0, +26.0, +80.0):
        import_stl(os.path.join(MECH, "cage_diag_brace_clip.stl"), mats["petg"], (p3 + ox, -80.0, 0.0))

    tgt = (0.0, 0.0, 12.0 * MM)
    add_studio_lights(tgt, scale=2.2)
    orbit(cam, tgt, az_deg=-90.0, el_deg=54.0, dist=1.18, lens=50.0)
    scene.render.filepath = os.path.join(OUT, "cage_print_layout.png")
    bpy.ops.render.render(write_still=True)


def main():
    render_assembly_hero()
    render_cage_closeup()
    render_exploded_detail()
    render_print_layout()
    print("All 4 rover cage studio renders complete!")


main()
