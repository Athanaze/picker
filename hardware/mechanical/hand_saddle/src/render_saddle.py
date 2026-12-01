"""Blender Cycles studio renders for the STM32G431 (28x34 mm) Amazing Hand dorsal saddle.

Run headless:
  blender -b --factory-startup -P render_saddle.py -- --work <mesh dir> --glb <pcb.glb> \
      --out <dir> --mode hero|closeup|underside|clearance|exploded|print [--mech <dir>] \
      [--samples N] [--res WxH] [--cam 25deg|45deg]
"""
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
A = {}
i = 0
while i < len(argv):
    A[argv[i].lstrip("-")] = argv[i + 1]
    i += 2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

WORK = A["work"]
FING = os.path.join(os.path.dirname(WORK.rstrip("/")), "fingers")
CAM = A.get("cam", P.CAMERA)
SFX = "" if CAM == P.CAMERA else "_" + CAM
P.use_camera(CAM)
MODE = A.get("mode", "hero")
RES = [int(v) for v in A.get("res", "1600x1200").split("x")]
SAMPLES = int(A.get("samples", "64"))
MM = 0.001

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def mat(name, rgb, rough=0.5, metal=0.0, coat=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
    return m


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c)


M = {
    "printed": mat("printed PETG", srgb("#e8772e"), 0.36, coat=0.25),
    "rigid": mat("hand PLA", srgb("#2b2d31"), 0.52),
    "soft": mat("hand TPU", srgb("#d9dadc"), 0.65),
    "finger": mat("finger", srgb("#ececec"), 0.58),
    "steel": mat("steel", srgb("#b9bcc2"), 0.28, metal=1.0),
    "brass": mat("brass", srgb("#d1a629"), 0.28, metal=1.0),
    "cam_pcb": mat("camera PCB", srgb("#1b1d22"), 0.40),
    "cam_lens": mat("lens", srgb("#0b0c0e"), 0.14, coat=1.0),
    "arm": mat("SO-101", srgb("#f2f2f2"), 0.48),
    "servo": mat("servo", srgb("#202124"), 0.44),
    "plug": mat("GH plug", srgb("#f4f1e8"), 0.45),
    "usb": mat("USB overmold", srgb("#1b1d22"), 0.46),
    "tie": mat("zip tie", srgb("#f7f7f2"), 0.50),
    "F1": mat("F1 thumb", srgb("#d62728"), 0.44),
    "F2": mat("F2 index", srgb("#1f77b4"), 0.44),
    "F3": mat("F3 middle", srgb("#2ca02c"), 0.44),
    "F4": mat("F4 ring", srgb("#9467bd"), 0.44),
    "cable": mat("cable", srgb("#23252a"), 0.52),
    "mic_cone": mat("mic acoustic clearance", srgb("#0088cc"), 0.15, alpha=0.28),
    "boot_halo": mat("boot access", srgb("#f4a200"), 0.18, alpha=0.26),
}

GROUPS = {}


def add(obj, group):
    GROUPS.setdefault(group, []).append(obj)
    return obj


def stl(path, material, group, smooth=True):
    if not os.path.exists(path):
        print("missing", path)
        return None
    bpy.ops.wm.stl_import(filepath=path, global_scale=MM)
    o = bpy.context.selected_objects[0]
    o.data.materials.clear()
    o.data.materials.append(material)
    if smooth:
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
        except Exception:  # noqa: BLE001
            pass
    return add(o, group)


def box(c, size, material, group, rot=None):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=Vector(c) * MM)
    o = bpy.context.active_object
    o.scale = Vector(size) * MM
    if rot:
        o.rotation_euler = rot
    o.data.materials.append(material)
    return add(o, group)


def curve(points, radius, material, group, name="cable"):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius * MM
    cu.bevel_resolution = 3
    cu.resolution_u = 10
    sp = cu.splines.new("NURBS")
    sp.points.add(len(points) - 1)
    for p, q in zip(sp.points, points):
        p.co = (q[0] * MM, q[1] * MM, q[2] * MM, 1.0)
    sp.order_u = 3
    sp.use_endpoint_u = True
    o = bpy.data.objects.new(name, cu)
    scene.collection.objects.link(o)
    o.data.materials.append(material)
    return add(o, group)


def tie(p, axis_dir, r, group):
    bpy.ops.mesh.primitive_torus_add(
        major_radius=(r + 0.9) * MM, minor_radius=0.55 * MM,
        location=Vector(p) * MM, major_segments=24, minor_segments=8,
    )
    o = bpy.context.active_object
    o.rotation_euler = Vector(axis_dir).to_track_quat("Z", "Y").to_euler()
    o.scale = (1.0, 1.35, 1.0)
    o.data.materials.append(M["tie"])
    return add(o, group)


def import_pcb(glb_path, origin_mm):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=glb_path)
    pcb_objs = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new("PCB", None)
    scene.collection.objects.link(root)
    for o in pcb_objs:
        if o.parent is None:
            o.parent = root
    root.location = Vector(origin_mm) * MM
    GROUPS["pcb"] = [root]
    return root


def add_plugs_and_cables(include_arm_ties=True, include_cam_cable=True):
    routes = P.cable_routes()
    zc = P.PCB_ORIGIN[2] + P.PCB_T + P.GH_PLUG["zc"]
    for k, (side, yb) in P.GH_CENTRES_Y.items():
        fx = P.PCB_ORIGIN[0] + P.GH_FACE_X[side]
        sgn = -1 if side == "L" else 1
        box((fx + sgn * 1.6, P.PCB_ORIGIN[1] + yb, zc), (6.4, 4.45, 3.0), M["plug"], "plugs")
        lim = 12 if k == "F1" else 7
        pts = routes[k] if include_arm_ties else routes[k][:lim]
        curve(pts, 0.95, M[k], "cables_fsr", "cable " + k)
    ux = P.PCB_ORIGIN[0] + P.USB_CX
    uy = P.PCB_ORIGIN[1] + P.USB_FACE_Y
    uz = P.PCB_ORIGIN[2] + P.PCB_T + P.USB_PLUG["zc"]
    box((ux, uy - 3.2, uz), (8.3, 6.6, 2.5), M["steel"], "plugs")
    box((ux, uy - 6.5 - 9.0, uz), (11.0, 18.0, 6.5), M["usb"], "plugs")
    curve(routes["USB"][:4] if not include_arm_ties else routes["USB"], 1.9, M["cable"], "cables_other", "cable USB")
    if include_cam_cable:
        curve(routes["CAM"], 1.7, M["cable"], "cables_other", "cable camera")
    for name, (ax, ay, aa) in P.ANCHORS.items():
        if not include_cam_cable and name == "CAM":
            continue
        d = (math.cos(math.radians(aa)), math.sin(math.radians(aa)), 0.0)
        if name == "F4" and include_cam_cable:
            tie((ax, ay, P.SEAT_Z - P.GROOVE_D + 2.2), d, 2.6, "ties")
        else:
            tie((ax, ay, P.SEAT_Z - P.GROOVE_D + 0.6), d, 1.0 if name != "CAM" else 1.7, "ties")
    za = P.USB_CHANNEL["anchor_z"]
    tie((P.USB_ANCHOR["xc"] + 0.5, P.USB_ANCHOR["yc"], za + 2.4), (0, 1, 0), 3.0 if include_cam_cable else 2.2, "ties")
    if include_arm_ties:
        for z in P.ARM["tie_z"]:
            tie((-23.2, (P.ARM["y0"] + P.ARM["y1"]) / 2, z), (0, 0, 1), 1.0, "ties")
    if include_cam_cable:
        _, u_c, _ = P.cam_axes()
        tie(P.cam_to_hand(7.0, P.tie_y(), -10.9), u_c, 1.8, "ties")


W = lambda n: os.path.join(WORK, n)  # noqa: E731

if MODE == "print":
    mech = A["mech"]
    o1 = stl(os.path.join(mech, "fsr_saddle_original.stl"), M["printed"], "print", smooth=False)
    o1.location = Vector((-64.0, -52.0, 0.0)) * MM
    for i_, c_ in enumerate(P.CAMERAS):
        o2 = stl(os.path.join(mech, P.CAMERAS[c_]["file"] + ".stl"), M["printed"], "print", smooth=False)
        o2.location = Vector((34.0, -55.0 + 54.0 * i_, 0.0)) * MM
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, 0, -0.0002))
    bed = bpy.context.active_object
    bed.scale = (0.25, 0.21, 1.0)
    bed.data.materials.append(mat("bed", srgb("#343840"), 0.55))

elif MODE == "underside":
    # Two saddles side-by-side on a light studio floor:
    # Left: flipped upside-down (print orientation, pegs & underside ribs/pockets visible)
    # Right: right-side-up (seat face up, showing USB_LEG_RELIEF pockets, lowered USB channel,
    #        M2/M3 brass inserts, and widened GH1.25/CAM cable grooves & zip-tie tunnels)
    mech = A["mech"]
    s_flip = stl(os.path.join(mech, "fsr_saddle_original.stl"), M["printed"], "s_flip", smooth=False)
    bpy.context.view_layer.update()
    bb1 = [s_flip.matrix_world @ Vector(c) for c in s_flip.bound_box]
    c1 = sum(bb1, Vector()) / 8.0
    s_flip.location = Vector((-0.044 - c1.x, -0.005 - c1.y, -min(v.z for v in bb1)))

    s_top = stl(W("saddle.stl"), M["printed"], "s_top", smooth=False)
    ins_top = stl(W("inserts.stl"), M["brass"], "s_top", smooth=True)
    bpy.context.view_layer.update()
    bb2 = [s_top.matrix_world @ Vector(c) for c in s_top.bound_box]
    c2 = sum(bb2, Vector()) / 8.0
    zmin2 = min(v.z for v in bb2)
    dx2, dy2, dz2 = 0.056 - c2.x, 0.002 - c2.y, -zmin2
    for obj in (s_top, ins_top):
        obj.location = obj.location + Vector((dx2, dy2, dz2))

    bpy.ops.mesh.primitive_plane_add(size=1.2, location=(0, 0, -0.0002))
    floor = bpy.context.active_object
    floor.data.materials.append(mat("studio_floor", srgb("#dfe3ea"), 0.65))

elif MODE == "clearance":
    stl(W("saddle.stl"), M["printed"], "saddle", smooth=False)
    stl(W("bracket.stl"), M["printed"], "bracket", smooth=False)
    stl(W("inserts.stl"), M["brass"], "inserts")
    stl(W("screws_pcb.stl"), M["steel"], "screws_pcb")
    stl(W("screws_cam.stl"), M["steel"], "screws_cam")
    import_pcb(A["glb"], P.PCB_ORIGIN)
    add_plugs_and_cables(include_arm_ties=False, include_cam_cable=True)
    # Sleek translucent upward acoustic cone above MK1 (ZTS6216 top-port mic)
    mx, my, _ = P.board_to_hand(*P.MK1_XY)
    mz0 = P.SEAT_Z + P.PCB_T + P.MK1_TOP_Z + 0.1
    bpy.ops.mesh.primitive_cone_add(
        vertices=48, radius1=1.2 * MM, radius2=6.8 * MM, depth=15.0 * MM,
        location=Vector((mx, my, mz0 + 7.5)) * MM,
    )
    cone = bpy.context.active_object
    cone.data.materials.append(M["mic_cone"])
    # Sleek translucent access cylinder above SW1 BOOT (clear of MK1 cone)
    bx, by, _ = P.board_to_hand(*P.BOOT_XY)
    bz0 = P.SEAT_Z + P.PCB_T + 1.65
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=3.2 * MM, depth=14.0 * MM,
        location=Vector((bx, by, bz0 + 7.0)) * MM,
    )
    bcyl = bpy.context.active_object
    bcyl.data.materials.append(M["boot_halo"])
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.025, -0.05, -0.026))
    floor = bpy.context.active_object
    floor.data.materials.append(mat("studio_floor", srgb("#e3e7ee"), 0.65))

else:
    # Full hand assembly scene (hero, closeup, exploded)
    for k, m in (("Top_Shell", "rigid"), ("Hand_Plate", "rigid"), ("Wrist_Interface", "rigid"),
                 ("Palm_Shell", "soft"), ("SO_ARM_Interface", "rigid")):
        stl(W("hand_%s.stl" % k), M[m], "hand")
    finger_idx = int(A.get("finger_pose", "0"))
    for n in P.FINGERS:
        stl(os.path.join(FING, "%s_%02d.stl" % (n, finger_idx)), M["finger"], "hand")
    for k, m in (("so101_wrist_motor", "servo"), ("so101_wrist_roll_pitch", "arm"), ("so101_lower_arm", "arm"),
                 ("so101_wrist_flex_motor", "servo"), ("so101_motor_holder_wrist", "arm")):
        stl(W(k + ".stl"), M[m], "arm")
    stl(W("saddle.stl"), M["printed"], "saddle", smooth=False)
    stl(W("bracket%s.stl" % SFX), M["printed"], "bracket", smooth=False)
    for k, m in (("cam_board", "cam_pcb"), ("cam_back", "cam_pcb"), ("cam_conn", "plug"), ("cam_holder", "cam_pcb"),
                 ("cam_lens", "cam_lens")):
        stl(W(k + SFX + ".stl"), M[m], "camera")
    stl(W("screws_shell.stl"), M["steel"], "screws_shell")
    stl(W("screws_pcb.stl"), M["steel"], "screws_pcb")
    stl(W("screws_cam.stl"), M["steel"], "screws_cam")
    stl(W("screws_module%s.stl" % SFX), M["steel"], "screws_module")
    stl(W("inserts.stl"), M["brass"], "inserts")
    import_pcb(A["glb"], P.PCB_ORIGIN)
    add_plugs_and_cables(include_arm_ties=True, include_cam_cable=True)


def shift(group, v):
    for o in GROUPS.get(group, []):
        o.location = o.location + Vector(v) * MM


if MODE == "exploded":
    for g in ("cables_fsr", "cables_other", "ties", "plugs"):
        for o in GROUPS.get(g, []):
            o.hide_render = True
    shift("saddle", (0, 0, 28))
    shift("inserts", (0, 0, 40))
    shift("screws_shell", (0, 0, 66))
    shift("pcb", (0, 0, 56))
    shift("screws_pcb", (0, 0, 74))
    _, _, d_ = P.cam_axes()
    shift("bracket", (0, 22, 58))
    shift("screws_cam", (0, 22, 92))
    shift("camera", tuple(22 * a + b for a, b in zip(d_, (0, 22, 58))))
    shift("screws_module", tuple(40 * a + b for a, b in zip(d_, (0, 22, 58))))
    for o in GROUPS.get("arm", []):
        o.hide_render = True


# ------------------------------------------------------------------------------ world, lights, Cycles
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (*srgb("#eef0f4"), 1.0)
bg.inputs["Strength"].default_value = float(A.get("world", "0.40"))


def area(name, loc, target, size, power, color=(1, 1, 1)):
    li = bpy.data.lights.new(name, "AREA")
    li.size = size
    li.energy = power
    li.color = color
    o = bpy.data.objects.new(name, li)
    scene.collection.objects.link(o)
    o.location = Vector(loc)
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


ctr = Vector((0.02, -0.04, 0.02)) if MODE not in ("print", "underside") else Vector((0.0, 0.0, 0.02))
LP = float(A.get("light", "1.0"))
area("key", (-0.30, -0.32, 0.48), ctr, 0.38, 15 * LP)
area("fill", (0.36, -0.15, 0.28), ctr, 0.50, 7 * LP)
area("rim", (0.10, 0.42, 0.32), ctr, 0.32, 10 * LP)
area("under", (0.0, -0.05, -0.35), ctr, 0.60, 2.5 * LP)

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
except Exception as e:  # noqa: BLE001
    print("GPU setup failed:", e)
print("Cycles device:", gpu or "CPU (4 threads)")
scene.render.resolution_x, scene.render.resolution_y = RES
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError:
    pass

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.clip_start = 0.005
cam.data.clip_end = 5.0


def look(cam_loc, target, lens=50.0):
    cam.location = Vector(cam_loc)
    q = (Vector(target) - Vector(cam_loc)).to_track_quat("-Z", "Y")
    cam.rotation_euler = q.to_euler()
    cam.data.lens = lens


def orbit(target, az_deg, el_deg, dist, lens):
    az, el = math.radians(az_deg), math.radians(el_deg)
    loc = Vector(target) + dist * Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
    look(loc, target, lens)


OUT = A["out"]
os.makedirs(OUT, exist_ok=True)
if MODE == "hero":
    tgt = Vector((24.0, -30.0, 18.0)) * MM
    orbit(tgt, float(A.get("az", "205")), float(A.get("el", "28")), float(A.get("dist", "0.41")), 55.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "saddle_hero.png"))
elif MODE == "closeup":
    tgt = Vector((24.5, -50.0, 36.5)) * MM
    orbit(tgt, float(A.get("az", "232")), float(A.get("el", "54")), float(A.get("dist", "0.185")), 65.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "saddle_closeup.png"))
elif MODE == "underside":
    tgt = Vector((0.005, 0.0, 0.018))
    orbit(tgt, float(A.get("az", "252")), float(A.get("el", "42")), float(A.get("dist", "0.38")), 52.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "saddle_underside_panel.png"))
elif MODE == "clearance":
    tgt = Vector((22.0, -52.0, 35.0)) * MM
    orbit(tgt, float(A.get("az", "220")), float(A.get("el", "24")), float(A.get("dist", "0.215")), 60.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "saddle_clearance_panel.png"))
elif MODE == "exploded":
    tgt = Vector((24.0, -40.0, 46.0)) * MM
    orbit(tgt, float(A.get("az", "-38")), float(A.get("el", "16")), float(A.get("dist", "0.50")), 55.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "saddle_exploded.png"))
elif MODE == "print":
    orbit(Vector((0.0, 0.0, 0.012)), 245.0, 38.0, 0.36, 50.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "saddle_print_layout.png"))

bpy.ops.render.render(write_still=True)
print("render done", MODE, scene.render.filepath)
