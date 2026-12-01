"""Blender renders of the FSR-board mount on the Amazing Hand (hero, exploded, turntable, camera view).

Run headless (render_mount.sh does this):

  blender -b --factory-startup -P render_mount.py -- --work <mesh dir> --glb <pcb.glb> \
      --out <dir> --mode hero|closeup|front|exploded|print|turntable|camview [--samples N] [--res WxH]
      [--frames N] [--cam <camera pose in params.CAMERAS>]

<mesh dir> is the hand-frame mesh directory written by mechanical/src/build_mount.py (one hand
version) plus the SO-101 meshes from mechanical/src/export_context.py. <pcb.glb> is the board
exported by `kicad-cli pcb export glb --drill-origin` (board frame, metres). Every number about
the mount comes from mechanical/src/params.py, which this script imports.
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
SRC = A.get("src", os.path.normpath(os.path.join(HERE, "..", "..", "..", "fsr_usb_ch32x035", "mechanical", "src")))
sys.path.insert(0, SRC)
import params as P  # noqa: E402

WORK = A["work"]
FING = os.path.join(os.path.dirname(WORK.rstrip("/")), "fingers")
CAM = A.get("cam", P.CAMERA)
SFX = "" if CAM == P.CAMERA else "_" + CAM          # build_mount.py's file suffix for this camera pose
P.use_camera(CAM)
MODE = A.get("mode", "hero")
RES = [int(v) for v in A.get("res", "1600x1200").split("x")]
SAMPLES = int(A.get("samples", "96"))
MM = 0.001

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


# ------------------------------------------------------------------------------ materials
def mat(name, rgb, rough=0.5, metal=0.0, coat=0.0, sss=0.0, alpha=1.0):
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
    "printed": mat("printed PETG", srgb("#e8772e"), 0.38, coat=0.25),
    "rigid": mat("hand PLA", srgb("#2b2d31"), 0.55),
    "soft": mat("hand TPU", srgb("#d9dadc"), 0.65),
    "finger": mat("finger", srgb("#ececec"), 0.6),
    "steel": mat("steel", srgb("#b9bcc2"), 0.3, metal=1.0),
    "brass": mat("brass", srgb("#c9a227"), 0.3, metal=1.0),
    "cam_pcb": mat("camera PCB", srgb("#1b1d22"), 0.4),
    "cam_lens": mat("lens", srgb("#0b0c0e"), 0.15, coat=1.0),
    "arm": mat("SO-101", srgb("#f2f2f2"), 0.5),
    "servo": mat("servo", srgb("#202124"), 0.45),
    "plug": mat("GH plug", srgb("#f4f1e8"), 0.45),
    "usb": mat("USB overmold", srgb("#16171a"), 0.5),
    "tie": mat("zip tie", srgb("#f7f7f2"), 0.5),
    "F1": mat("F1 thumb", srgb("#d62728"), 0.45),
    "F2": mat("F2 index", srgb("#1f77b4"), 0.45),
    "F3": mat("F3 middle", srgb("#2ca02c"), 0.45),
    "F4": mat("F4 ring", srgb("#9467bd"), 0.45),
    "cable": mat("cable", srgb("#1d1e21"), 0.55),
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
        except Exception:      # noqa: BLE001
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
    bpy.ops.mesh.primitive_torus_add(major_radius=(r + 0.9) * MM, minor_radius=0.55 * MM,
                                     location=Vector(p) * MM, major_segments=24, minor_segments=8)
    o = bpy.context.active_object
    o.rotation_euler = Vector(axis_dir).to_track_quat("Z", "Y").to_euler()
    o.scale = (1.0, 1.35, 1.0)
    o.data.materials.append(M["tie"])
    return add(o, group)


# ------------------------------------------------------------------------------ scene content
W = lambda n: os.path.join(WORK, n)          # noqa: E731
if MODE == "print":
    # the printable STLs as they lie on the bed (print orientation), on a 250 x 210 bed plate
    mech = A["mech"]
    o1 = stl(os.path.join(mech, "fsr_saddle_original.stl"), M["printed"], "print", smooth=False)
    o1.location = Vector((-60.0, -50.0, 0.0)) * MM
    for i_, c_ in enumerate(P.CAMERAS):
        o2 = stl(os.path.join(mech, P.CAMERAS[c_]["file"] + ".stl"), M["printed"], "print", smooth=False)
        o2.location = Vector((30.0, -55.0 + 52.0 * i_, 0.0)) * MM
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, 0, -0.0002))
    bed = bpy.context.active_object
    bed.scale = (0.25, 0.21, 1.0)
    bed.data.materials.append(mat("bed", srgb("#3a3d44"), 0.6))

HAND_SCENE = MODE != "print"
for k, m in (("Top_Shell", "rigid"), ("Hand_Plate", "rigid"), ("Wrist_Interface", "rigid"),
             ("Palm_Shell", "soft"), ("SO_ARM_Interface", "rigid")):
    if HAND_SCENE:
        stl(W("hand_%s.stl" % k), M[m], "hand")
if HAND_SCENE:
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

    # PCB from KiCad (GLB, board frame, metres)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=A["glb"])
    pcb_objs = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new("PCB", None)
    scene.collection.objects.link(root)
    for o in pcb_objs:
        if o.parent is None:
            o.parent = root
    root.location = Vector(P.PCB_ORIGIN) * MM
    GROUPS["pcb"] = [root]

    # GH plugs, USB plug, cables and ties
    routes = P.cable_routes()
    zc = P.PCB_ORIGIN[2] + P.PCB_T + P.GH_PLUG["zc"]
    for k, (side, yb) in P.GH_CENTRES_Y.items():
        fx = P.PCB_ORIGIN[0] + P.GH_FACE_X[side]
        sgn = -1 if side == "L" else 1
        box((fx + sgn * 1.6, P.PCB_ORIGIN[1] + yb, zc), (6.4, 4.45, 3.0), M["plug"], "plugs")
        curve(routes[k], 0.95, M[k], "cables_fsr", "cable " + k)
    ux = P.PCB_ORIGIN[0] + P.USB_CX
    uy = P.PCB_ORIGIN[1] + P.USB_FACE_Y
    uz = P.PCB_ORIGIN[2] + P.PCB_T + P.USB_PLUG["zc"]
    box((ux, uy - 3.2, uz), (8.3, 6.6, 2.5), M["steel"], "plugs")
    box((ux, uy - 6.5 - 9.0, uz), (11.0, 18.0, 6.5), M["usb"], "plugs")
    curve(routes["USB"], 1.9, M["cable"], "cables_other", "cable USB")
    curve(routes["CAM"], 1.7, M["cable"], "cables_other", "cable camera")
    for name, (ax, ay, aa) in P.ANCHORS.items():
        d = (math.cos(math.radians(aa)), math.sin(math.radians(aa)), 0.0)
        if name == "F4":       # one tie round the F4 cable and the camera cable lying on it
            tie((ax, ay, P.SEAT_Z - P.GROOVE_D + 2.2), d, 2.6, "ties")
        else:
            tie((ax, ay, P.SEAT_Z - P.GROOVE_D + 0.6), d, 1.0 if name != "CAM" else 1.7, "ties")
    za = P.USB_CHANNEL["anchor_z"]
    tie((P.USB_ANCHOR["xc"] + 1.0, P.USB_ANCHOR["yc"], za + 2.8), (0, 1, 0), 3.2, "ties")   # USB + camera cables
    for z in P.ARM["tie_z"]:
        tie((-23.2, (P.ARM["y0"] + P.ARM["y1"]) / 2, z), (0, 0, 1), 1.0, "ties")
    r_c, u_c, d_c = P.cam_axes()
    tie(P.cam_to_hand(7.0, P.tie_y(), -10.9), u_c, 1.8, "ties")          # camera cable on the bracket leg




# ------------------------------------------------------------------------------ exploded offsets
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
    r_, u_, d_ = P.cam_axes()
    shift("bracket", (0, 22, 58))
    shift("screws_cam", (0, 22, 92))
    shift("camera", tuple(22 * a + b for a, b in zip(d_, (0, 22, 58))))
    shift("screws_module", tuple(40 * a + b for a, b in zip(d_, (0, 22, 58))))
if MODE in ("hero", "turntable", "exploded"):
    for o in GROUPS.get("arm", []):
        o.hide_render = MODE == "exploded"


# ------------------------------------------------------------------------------ world, lights, render settings
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (*srgb("#eef0f3"), 1.0)
bg.inputs["Strength"].default_value = float(A.get("world", "0.35"))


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


ctr = Vector((0.02, -0.03, 0.0))
LP = float(A.get("light", "1.0"))
area("key", (-0.30, -0.30, 0.45), ctr, 0.35, 14 * LP)
area("fill", (0.35, -0.15, 0.25), ctr, 0.5, 6 * LP)
area("rim", (0.10, 0.40, 0.30), ctr, 0.3, 9 * LP)
area("under", (0.0, 0.0, -0.4), ctr, 0.6, 2 * LP)

scene.render.engine = "CYCLES"
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = True
scene.render.threads_mode = "FIXED"          # stay polite on a shared machine (CPU fallback)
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
except Exception as e:         # noqa: BLE001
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


def look(cam_loc, target, lens=50.0, up=None):
    cam.location = Vector(cam_loc)
    q = (Vector(target) - Vector(cam_loc)).to_track_quat("-Z", "Y")      # camera looks down -Z, Y is up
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
    orbit(tgt, float(A.get("az", "203")), float(A.get("el", "27")), float(A.get("dist", "0.41")), 55.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "mount_hero.png"))
    bpy.ops.render.render(write_still=True)
elif MODE == "closeup":
    tgt = Vector((24.5, -52.0, 36.0)) * MM
    orbit(tgt, float(A.get("az", "236")), float(A.get("el", "50")), float(A.get("dist", "0.22")), 60.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "mount_closeup.png"))
    bpy.ops.render.render(write_still=True)
elif MODE == "front":
    tgt = Vector((24.0, -10.0, 25.0)) * MM
    orbit(tgt, float(A.get("az", "122")), float(A.get("el", "24")), float(A.get("dist", "0.46")), 55.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "mount_front.png"))
    bpy.ops.render.render(write_still=True)
elif MODE == "print":
    orbit(Vector((0.0, 0.0, 0.01)), 245.0, 38.0, 0.36, 50.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "print_layout.png"))
    bpy.ops.render.render(write_still=True)
elif MODE == "exploded":
    tgt = Vector((24.0, -40.0, 45.0)) * MM
    orbit(tgt, float(A.get("az", "-38")), float(A.get("el", "16")), float(A.get("dist", "0.50")), 55.0)
    scene.render.filepath = os.path.join(OUT, A.get("name", "mount_exploded.png"))
    bpy.ops.render.render(write_still=True)
elif MODE == "turntable":
    n = int(A.get("frames", "72"))
    tgt = Vector((24.0, -30.0, 5.0)) * MM
    fdir = os.path.join(OUT, "frames")
    os.makedirs(fdir, exist_ok=True)
    for f in range(n):
        orbit(tgt, 214.0 + 360.0 * f / n, 28.0, 0.62, 50.0)
        scene.render.filepath = os.path.join(fdir, "f%03d.png" % f)
        bpy.ops.render.render(write_still=True)
elif MODE == "camview":
    for g in ("arm",):
        for o in GROUPS.get(g, []):
            o.hide_render = True
    r_, u_, d_ = (Vector(a) for a in P.cam_axes())
    c = Vector(P.LENS_C) + d_ * 0.6
    cam.location = c * MM
    m = Matrix((r_, u_, -d_)).transposed()      # camera looks down its -Z
    cam.rotation_euler = m.to_euler()
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.angle = math.radians(float(A.get("hfov", "86")))
    for o in GROUPS.get("camera", []):
        o.hide_render = True
    if finger_idx != 0:       # cable routes are drawn for open fingers only
        for o in GROUPS.get("cables_fsr", []):
            o.hide_render = True
    scene.render.filepath = os.path.join(OUT, A.get("name", "camera_view.png"))
    bpy.ops.render.render(write_still=True)
print("render done", MODE)
