"""Design parameters for the 2-DOF 50 cm 3-Rod Ruled-Hyperboloid Carbon-Fiber Camera Arm.

All lengths in mm, angles in degrees. Plain Python (no FreeCAD import) so that the FreeCAD CAD
builder, trimesh/manifold3d/PrusaSlicer verifier, and Blender Cycles studio renderer share a
single parametric source of truth.

Target hardware:
  - Carbon-fiber rods: 3x straight uncut Ø 2.5 mm x 500.0 mm pultruded solid CF rods (4-pack -> 1 spare, ZERO cuts!)
  - Actuators: 2x Surpass Hobby S2000ML 20kg digital metal-gear servos
      Body: 40.4 x 20.0 x 43.5 mm, 25T spline, >= 27 kgf*cm @ 7.4 V (20 kgf*cm @ 6.0 V)
      Mounting flange: 54.5 x 20.0 x 2.5 mm, 4x M3 holes on 49.5 x 10.0 mm pattern
      Horns: supports BOTH Ø 20 mm aluminum 25T clamp disc (4x M3 @ R = 7.0 mm) AND stock 25T 4-arm cross horn
  - Kinematics (Option A — Base Pan +/-90 deg + Base Pitch 0..85 deg):
      Pan = 0 deg -> boom faces +X; Pitch = 0 deg -> horizontal (+X); Pitch = 45 deg -> Home; Pitch = 75 deg -> Overhead
      GPIO12 (PWM0) = Pan Servo #1, GPIO13 (PWM1) = Pitch Servo #2, external 6-7.4 V UBEC
  - Cameras: Universal tip mount for 1/4"-20 tripod webcams (Logitech QuickCam / EMEET C960 / PIXY 2K),
      32x32 mm UVC modules (27 mm M2 square), AND AI-Thinker ESP32-CAM (27.0 x 40.5 mm) clip-on cradle
  - Base mounting: 44 x 44 mm M4 square (bolts directly to rover_cage bottom/top deck or C-clamps to a desk)
"""
import math

DESIGN_DATE = "2026-12-06"

# ------------------------------------------------------------------------------------------
# Carbon-fiber rod stock (3x straight uncut Ø 2.5 x 500.0 mm pultruded rods; 4-pack -> 1 spare)
ROD_D = 2.50                 # nominal solid pultruded carbon-fiber rod OD (mm)
ROD_LEN = 500.0              # exact uncut stock rod length (mm) — ZERO cuts!
ROD_QTY = 3                  # active rods in hyperboloid lattice (1 spare left from 4-pack)
ROD_CLEARANCE = 0.20         # tuneable fit clearance (+0.20 mm -> Ø 2.70 mm nominal; test via fit gauge!)
ROD_BORE_D = ROD_D + ROD_CLEARANCE   # 2.70 mm nominal bore along exact 3D rod direction vector

# Carbon-fiber material constants (conservative unidirectional pultruded CF)
CF_MODULUS_PA = 125e9        # 125 GPa axial Young's modulus (typical 120-135 GPa)
CF_DENSITY_KG_M3 = 1550.0    # 1.55 g/cm^3
PETG_DENSITY_G_CM3 = 1.27    # 1.27 g/cm^3

# ------------------------------------------------------------------------------------------
# Ruled-Hyperboloid Lattice Geometry (exact analytic straight lines P_i(t) = (1-t) P_root + t P_tip)
# Root & tip rod azimuths at {60, 180, 300} deg:
#   - Because Δφ = 120 deg = 360/3, tip sockets land on the exact same {60, 180, 300} deg symmetry!
#   - Leaves +X (0 deg) wide open at tip for the front ESP32-CAM cradle & 1/4"-20 thumbscrew finger bay!
#   - At horizontal pitch (gravity along +X_boom), TWO rods (60 & 300 deg) share compressive bending at root
#     while ONE rod (180 deg) takes pure tension — halving root buckling compression!
HYPER = {
    "r_root": 28.0,          # root circle radius at rod seat (mm)
    "r_tip": 20.0,           # tip circle radius at rod seat (mm)
    "twist_deg": 120.0,      # helical twist Δφ from root seat to tip seat (deg)
    "phi0_deg": 60.0,        # base azimuth of rod 0 -> {60, 180, 300} deg
    "root_socket_depth": 18.0,  # axial engagement into cam_arm_hyper_root (mm)
    "tip_socket_depth": 16.0,   # axial engagement into cam_arm_hyper_tip (mm)
    "root_seat_z": 24.0,     # root rod seat height above pitch pivot axis in boom local Z (mm)
    "ring_fracs": (0.25, 0.50, 0.75),  # 3 intermediate spacer rings dividing exposed span into 4 equal bays
    "ring_h": 8.0,           # axial height of each skeletonized spacer ring (mm)
}

_dphi_rad = math.radians(HYPER["twist_deg"])
_cxy_sq = (
    HYPER["r_root"] ** 2
    + HYPER["r_tip"] ** 2
    - 2.0 * HYPER["r_root"] * HYPER["r_tip"] * math.cos(_dphi_rad)
)
HYPER_CXY = math.sqrt(_cxy_sq)                                  # 41.7612 mm
HYPER_H_TOTAL = math.sqrt(ROD_LEN ** 2 - _cxy_sq)               # 498.2529 mm (exact rod length = 500.000 mm!)
HYPER_TILT_DEG = math.degrees(math.asin(HYPER_CXY / ROD_LEN))   # 4.7911 deg from boom axis
HYPER_Z_ROOT_SEAT = HYPER["root_seat_z"]                        # 24.00 mm above pitch axis
HYPER_Z_ROOT_EXIT = HYPER_Z_ROOT_SEAT + HYPER["root_socket_depth"]  # 42.00 mm
HYPER_Z_TIP_SEAT = HYPER_Z_ROOT_SEAT + HYPER_H_TOTAL            # 522.2529 mm
HYPER_Z_TIP_ENTRY = HYPER_Z_TIP_SEAT - HYPER["tip_socket_depth"]    # 506.2529 mm
HYPER_H_SPAN = HYPER_Z_TIP_ENTRY - HYPER_Z_ROOT_EXIT            # 464.2529 mm exposed span
HYPER_BAY_LEN = HYPER_H_SPAN / 4.0                              # 116.063 mm axial bay length


def hyper_rod_endpoints(rod_idx):
    """Return exact (P_root, P_tip, u_dir) in boom local frame (pitch axis at origin, +Z along boom)."""
    phi_r = math.radians(HYPER["phi0_deg"] + 120.0 * rod_idx)
    phi_t = phi_r + _dphi_rad
    p0 = (
        HYPER["r_root"] * math.cos(phi_r),
        HYPER["r_root"] * math.sin(phi_r),
        HYPER_Z_ROOT_SEAT,
    )
    p1 = (
        HYPER["r_tip"] * math.cos(phi_t),
        HYPER["r_tip"] * math.sin(phi_t),
        HYPER_Z_TIP_SEAT,
    )
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    return p0, p1, (dx / L, dy / L, dz / L)


def hyper_point_at_z(rod_idx, z_boom):
    """Exact 3D point on straight rod `rod_idx` at boom axial coordinate `z_boom`."""
    p0, p1, _ = hyper_rod_endpoints(rod_idx)
    t = (z_boom - p0[2]) / (p1[2] - p0[2])
    return (
        p0[0] + t * (p1[0] - p0[0]),
        p0[1] + t * (p1[1] - p0[1]),
        z_boom,
    )


def hyper_station_info(z_boom):
    """Return (radius_mm, phi0_deg, points_3, dirs_3) at boom axial coordinate `z_boom`."""
    pts = [hyper_point_at_z(i, z_boom) for i in range(ROD_QTY)]
    dirs = [hyper_rod_endpoints(i)[2] for i in range(ROD_QTY)]
    r = math.hypot(pts[0][0], pts[0][1])
    phi0 = math.degrees(math.atan2(pts[0][1], pts[0][0]))
    return r, phi0, pts, dirs


def hyper_waist_info():
    """Exact analytic hourglass waist radius r_min and its boom Z coordinate."""
    p0, p1, _ = hyper_rod_endpoints(0)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    t_min = -(p0[0] * dx + p0[1] * dy) / (dx * dx + dy * dy)
    wx = p0[0] + t_min * dx
    wy = p0[1] + t_min * dy
    wz = p0[2] + t_min * (p1[2] - p0[2])
    return math.hypot(wx, wy), wz, t_min


HYPER_R_MIN, HYPER_Z_WAIST, HYPER_T_WAIST = hyper_waist_info()
HYPER_RING_ZS = tuple(HYPER_Z_ROOT_EXIT + f * HYPER_H_SPAN for f in HYPER["ring_fracs"])

# ------------------------------------------------------------------------------------------
# Surpass Hobby S2000ML 20kg Digital Metal-Gear Servo (standard 40x20x43.5 mm, 25T spline)
SERVO = {
    "body_l": 40.4,          # case length along flange axis
    "body_w": 20.0,          # case thickness/width
    "body_h_total": 43.5,    # bottom to top of 25T spline
    "below_flange": 28.0,    # case depth below underside of mounting flange
    "flange_t": 2.5,         # mounting flange thickness
    "above_flange": 9.5,     # upper case height above flange top (total case = 40.0 mm)
    "spline_h": 3.5,         # 25T spline protrusion above upper case top (40.0 + 3.5 = 43.5 mm)
    "spline_d": 6.0,         # 25T spline nominal OD (~5.9-6.0 mm)
    "shaft_offset": 10.2,    # spline offset from body center toward short end (10.0 mm from short end)
    "flange_l": 54.5,        # overall mounting flange length
    "flange_w": 20.0,        # mounting flange width
    "hole_dx": 49.5,         # 4x M3 mounting hole pitch lengthwise
    "hole_dy": 10.0,         # 4x M3 mounting hole pitch widthwise
    "pocket_l": 40.8,        # +0.4 mm slip fit pocket length
    "pocket_w": 20.4,        # +0.4 mm slip fit pocket width
    "stall_kgf_cm_7v4": 27.0,  # >= 27 kgf*cm @ 7.4 V
    "stall_kgf_cm_6v0": 20.0,  # >= 20 kgf*cm @ 6.0 V
    "mass_g": 62.0,          # typical metal-gear S2000ML mass
}

# Dual-compatibility 25T Servo Horn Interface (Aluminum Ø 20 mm clamp disc + Stock 4-arm plastic cross)
HORN = {
    "disc_od": 20.0,         # standard aluminum 25T clamp disc OD
    "disc_pocket_d": 21.0,   # +1.0 mm print clearance pocket
    "disc_bolt_r": 7.0,      # 4x M3 tapped holes at R = 7.0 mm (14.0 mm BCD)
    "cross_arm_r": 16.5,     # stock plastic 4-arm cross horn arm reach from center (33 mm span)
    "cross_arm_w": 6.6,      # generous channel width for tapered plastic cross arms (~5.8 mm max)
    "cross_pin_r": 12.5,     # outer M2/M2.5 mounting holes for stock plastic cross horn
    "pocket_depth": 3.2,     # recessed pocket depth (clears 3.0 mm alu 25T disc flange + 0.2 mm axial margin)
    "center_access_d": 6.8,  # clears M3 spline screw head (Ø 5.5 mm) & 2.5 mm hex driver
}

# Fastener geometry (shared M3 x 16 SHCS + DIN 934 M3 nuts + 1x M4 x 55/60 passive pivot bolt)
M3_CLEAR_D = 3.4             # clearance bore (45-deg teardrop on horizontal bores)
M3_NUT_AF = 5.75             # DIN 934 M3 hex nut (5.50 mm + 0.25 mm clearance)
M3_NUT_DEPTH = 2.8
M3_SCREW_LEN = 16.0

M4_CLEAR_D = 4.35            # snug low-play M4 clearance for passive pivot & base flange
M4_MOUNT_D = 4.4             # base flange mounting holes (M4 or M3 + washer)
M4_NUT_AF = 7.30             # DIN 934 M4 hex nut (7.00 mm + 0.30 mm clearance)
M4_NUT_THICK = 3.5           # pocket width for 3.2 mm M4 hex nut
M4_PIVOT_LEN = 55.0          # M4 x 55 mm (or M4 x 60 mm with extra washers)

M2_PILOT_D = 1.9             # M2 self-tapping pilot hole (32x32 UVC & stock cross horn)

# ------------------------------------------------------------------------------------------
# Part 1: Quick calibration rod fit gauge (cam_arm_rod_fit_gauge)
FIT_GAUGE = {
    "rod_steps": (0.05, 0.15, 0.25, 0.35),  # Ø 2.55, 2.65, 2.75, 2.85 mm test bores
    "bar_len": 74.0,
    "bar_w": 20.0,
    "bar_h": 5.0,
    "bore_y": 3.2,
    "label_y": -5.0,
    "bore_xs": (11.0, 24.0, 37.0, 50.0),
    "m3_x": 63.0,
    "label_depth": 0.6,
}

# ------------------------------------------------------------------------------------------
# Part 2: Rigid Pan Base (cam_arm_base) — Pan axis at (X=0, Y=0), Z=0 on deck
# Pan Servo #1 body center at (-10.2, 0), spline at (0, 0), flange seated at Z = 33.0 mm
BASE = {
    "flange_w": 68.0,        # 68 x 68 mm main square flange (X, Y in -34..+34)
    "rear_ext_x": -42.5,     # rear servo-ear housing extension on -X (Y in -14..+14)
    "flange_r": 6.0,
    "flange_t": 6.0,
    "mount_holes": [(-22.0, -22.0), (22.0, -22.0), (-22.0, 22.0), (22.0, 22.0)],
    "pocket_floor_z": 3.0,   # 3.0 mm solid floor under Pan Servo #1 (servo bottom at Z=5.0 -> 2.0 mm clearance)
    "flange_seat_z": 33.0,   # Pan Servo #1 flange bottom seats at Z=33.0 (flange top Z=35.5, case top Z=45.0, spline Z=48.5)
    "nut_slot_z": 24.0,      # side-entry captive M3 hex nut slots below flange seat (6.0 mm solid PETG above nut!)
    "wire_w": 9.2,           # rear wire tunnel width (passes 3-pin JR servo connector uncut!)
    "wire_z0": 3.0,
    "wire_z1": 13.5,         # + 45-deg gable roof -> apex Z=18.1 mm (0.0 mm2 overhang!)
    "thrust_z": 46.5,        # wide concentric low-friction thrust bearing track (1.5 mm above servo case Z=45.0!)
    "thrust_r_in": 20.8,     # Ø 41.6 mm inner bore (clears front servo flange corners at R=19.77 mm!)
    "thrust_r_out": 24.7,    # Ø 49.4 mm flat thrust track OD
    "lip_r_in": 25.0,        # Ø 50.0 mm centering collar ID (0.30 mm radial clearance to Ø 49.4 mm turret disc!)
    "lip_r_out": 27.0,       # Ø 54.0 mm exact centering lip OD (4.11 mm clear of 44x44 mm M4 corner bolts!)
    "lip_h": 3.0,            # upward centering lip Z = 46.5 .. 49.5 mm (0.0 mm2 overhang!)
}

# ------------------------------------------------------------------------------------------
# Part 3: Pan Turntable + Dual-Supported Pitch Yoke (cam_arm_turret)
# Assembly Z: turret bottom rests at Z_world = BASE["thrust_z"] + 0.30 = 46.80 mm (0.30 mm glide gap)
# Pitch axis at local (X = 0, Z = 45.0 mm) -> Z_world = 91.80 mm!
# Pitch Servo #2 mounted HORIZONTALLY on +Y active ear (spline pointing -Y along pitch axis);
# Passive M4 pivot ear on -Y side -> ~50.7 mm clear span!
TURRET = {
    "glide_gap": 0.30,       # axial clearance between base thrust track & turret underside
    "disc_r": 24.7,          # Ø 49.4 mm flat turntable base (fits inside Ø 50.0 mm base collar with 0.30 mm/side)
    "disc_h": 8.0,           # 3.0 mm horn pocket + 5.0 mm solid structural turntable deck
    "lip_clear_z": 3.5,      # flare outward only above Z = 3.5 mm (clears 3.0 mm base lip by 0.8 mm!)
    "pitch_z": 49.0,         # pitch pivot height in turret local Z (41.0 mm clear above Z=8 deck!)
    # Passive M4 pivot ear (-Y side): 8 mm ear + 5 mm coaxial outer boss -> M4 x 55 mm bolt ends at Y=+16.0 mm!
    "pass_y_in": -25.0,      # 1.0 mm washer/running gap from Y=-24.0 root hub
    "pass_y_out": -33.0,     # 8.0 mm thick rigid passive ear
    "pass_boss_y": -38.0,    # 5.0 mm coaxial M4 bolt-head boss (Y=-38..+16 = 54 mm -> exact M4 x 55 mm bolt!)
    "pass_ear_r": 12.0,      # rounded pivot boss radius around (X=0, Z=49.0)
    # Active Pitch Servo #2 ear (+Y side): horizontal S2000ML, flange bolts at X=+14.55 & X=-34.95, Z=49+/-5
    "act_y_in": 29.6,        # inner face of active servo ear (servo case protrudes to Y=+26.1, 2.1 mm clear of +24 hub!)
    "act_y_out": 35.6,       # 6.0 mm thick mounting wall; servo flange seats on outer face Y=+35.6..+38.1 (horn at Y=+21.3!)
    "act_x_front": 20.5,     # 6.0 mm meat in front of front servo bolt at X=+14.55
    "act_x_rear": -41.0,     # 6.0 mm meat behind rear servo bolt at X=-34.95
    "act_top_z": 61.5,       # top of front & rear mounting posts (7.5 mm above upper bolts at Z=54.0)
}
Z_TURRET_WORLD = BASE["thrust_z"] + TURRET["glide_gap"]     # 46.80 mm
Z_PITCH_WORLD = Z_TURRET_WORLD + TURRET["pitch_z"]          # 91.80 mm

# ------------------------------------------------------------------------------------------
# Part 4: Dual-Supported Hyperboloid Root Hub (cam_arm_hyper_root)
# Local frame: pitch axis at (0, 0, 0), +Z along boom toward tip, +Y toward Pitch Servo #2, +X camera-front
# Print orientation: upright (flat bottom at Z_boom = -16.0 translated to Z_print = 0.000 mm!)
ROOT_HUB = {
    "y_half": 24.0,          # 48.0 mm hub width (Y in -24..+24 -> 50.7 mm ear/servo clear span!)
    "z_bot": -16.0,          # flat bed base (clears 45-deg rotated cross horn arms & turret deck by 21 mm!)
    "hub_r": 16.0,           # pivot drum half-X width
    "m4_nut_y0": 1.2,        # captive M4 hex nut pocket inside hub (open bottom bay Y=5.0..16.5 behind horn!)
    "m4_nut_y1": 5.0,        # 3.8 mm wide pocket for 3.2 mm DIN 934 M4 hex nut (M4x50-55 bolt clears horn!)
    "bay_y0": 5.0,           # open bottom-access hardware bay behind +Y horn wall (45-deg roof -> 0 overhang!)
    "bay_y1": 16.5,          # 4.5 mm solid PETG horn flange wall Y=16.5..21.0 (+ 3.0 mm horn recess Y=21..24)
    "socket_r_boss": 4.6,    # Ø 9.2 mm outer boss around Ø 2.70 mm tilted rod socket (3.25 mm wall)
    "split_gap": 1.4,        # pinch split width on outer side of each socket
    "split_z_start": 27.5,   # 3.5 mm solid locating collar at socket bottom before split starts
    "ear_thick": 4.2,        # thickness of each radial M3 pinch ear (9.8 mm total across both ears)
    "ear_bolt_offset": 4.5,  # M3 bolt center radially outside boss center (R = 28 + 4.6 + 4.5 = 37.1 mm)
    "ear_outer_extra": 4.5,  # meat radially beyond M3 bolt center (R_max = 41.6 mm)
    "ear_bolt_z": 35.0,      # M3 pinch bolt height in boom Z
    "wire_bore_d": 12.0,     # central camera cable pass-through bore
}

# ------------------------------------------------------------------------------------------
# Parts 5, 6, 7: Sculpted Skeletonized Hyperboloid Spacer Rings (cam_arm_hyper_ring_1/2/3)
RING = {
    "height": HYPER["ring_h"],  # 8.0 mm axial thickness
    "boss_r": 4.1,           # Ø 8.2 mm rod boss (2.75 mm solid wall around Ø 2.70 mm tilted bore)
    "web_w": 3.4,            # sleek curved outer truss ring thickness
    "cable_id": 8.6,         # central USB/power cable guide loop ID
    "cable_wall": 2.0,       # central cable guide wall -> OD 12.6 mm (clears Ring 2 bosses at R=12.46-4.1=8.36!)
    "cable_slot": 3.2,       # side snap-in cable entry gate
    "spoke_w": 2.6,          # 3 radial spokes connecting central cable guide to rod bosses
    "flex_slit": 1.0,        # integral outer radial pinch-lock flexure slit (zero glue required!)
    "tie_slot_w": 3.2,       # 2.5 mm zip-tie lock slot width
    "tie_slot_t": 1.7,       # zip-tie slot thickness
    "label_depth": 0.8,      # crisp debossed index digit (1, 2, 3) depth on top face
}

# ------------------------------------------------------------------------------------------
# Part 8: Hyperboloid Tip Camera Head + Universal Camera Mount (cam_arm_hyper_tip)
# Local frame: boom +Z up; top camera deck at Z_boom = HYPER_Z_TIP_SEAT .. HYPER_Z_TIP_SEAT + 5.0
# Print orientation: flipped 180 deg around X so flat top camera deck rests on Z_print = 0.000 mm!
TIP_HEAD = {
    "deck_t": 5.0,           # 5.0 mm rigid camera bearing deck
    "deck_x0": -26.0,        # rear edge (clears 180-deg rod boss at X=-20-4.5=-24.5)
    "deck_x1": 26.5,         # front edge flush with ESP32-CAM cradle backplate front face (X=26.5 mm -> 0 interference!)
    "deck_half_y": 25.0,     # 50.0 mm wide (clears 60/300-deg bosses at Y=+/-17.32+/-4.5=+/-21.82)
    "deck_r": 6.0,
    "boss_r": 4.4,           # Ø 8.8 mm tip rod socket boss (3.05 mm wall)
    "ring_w": 3.4,           # perimeter connecting web between the 3 tip rod sockets
    "flex_slit": 1.0,        # zero-glue zip-tie pinch slit on each tip socket
    "tripod_slot_w": 6.8,    # 1/4"-20 UNC (6.35 mm) clearance slot
    "tripod_slot_l": 14.0,   # elongated balance slot (open Ø 31 mm underside bay for thumbscrew knob!)
    "tripod_cx": 1.0,        # slot center X_boom
    "uvc_sq": 27.0,          # 32x32 mm UVC module M2 hole square
    "uvc_cx": 1.0,
    # Front AI-Thinker ESP32-CAM (27.0 x 40.5 mm) clip-on cradle facing +X_boom (down-forward!)
    "esp_pcb_w": 27.0,
    "esp_pcb_h": 40.5,
    "esp_pcb_t": 1.8,
    "esp_clear_w": 0.6,      # 27.6 mm inside guide rails
    "esp_rail_w": 3.0,       # side rail wall thickness -> 33.6 mm outer cradle width
    "esp_back_x0": 23.0,     # backplate inner face (8.5 mm clear of 60/300-deg rod bosses at X=14.4!)
    "esp_back_t": 3.5,       # backplate X = 23.0 .. 26.5 mm
    "esp_rail_depth": 4.5,   # rail projection X = 26.5 .. 31.0 mm (holds PCB + rear ESP32 RF can cleanly)
    "esp_lip_w": 1.6,        # gentle front retaining clip lip (leaves 24.4 mm center open for OV2640 lens!)
    "esp_h_total": 43.0,     # cradle height along -Z_boom from top deck face (holds 40.5 mm PCB + 2.5 mm stop)
    "esp_tie_zs": (12.0, 32.0),  # zip-tie slot distances from top deck face (45-deg gable roofs -> 0 overhang!)
}

# Kinematic sweep test points (Option A: Pan -90..+90 deg, Pitch 0..85 deg)
PAN_SWEEP_DEGS = (-90.0, 0.0, 90.0)
PITCH_SWEEP_DEGS = (0.0, 30.0, 60.0, 85.0)
PITCH_HOME_DEG = 45.0        # Mission Control Home preset (0 deg pan, 45 deg pitch)
PITCH_OVERHEAD_DEG = 75.0    # Mission Control Overhead preset
PITCH_FORWARD_DEG = 20.0     # Mission Control Forward preset


def structural_summary(printed_masses_g=None):
    """Compute exact hyperboloid mechanics: Euler buckling, deflection, torque, and mass budget."""
    import math as _m

    d = ROD_D * 1e-3
    L_tot = ROD_LEN * 1e-3
    L_bay = (HYPER_BAY_LEN / math.cos(math.radians(HYPER_TILT_DEG))) * 1e-3  # true slant length per bay
    A_rod = _m.pi * (d / 2.0) ** 2
    I_rod = _m.pi * (d ** 4) / 64.0
    m_3rods_g = 3.0 * A_rod * L_tot * CF_DENSITY_KG_M3 * 1000.0

    # Euler critical buckling load per rod (pin-pin K=1.0 conservative)
    P_cr_unbraced = (_m.pi ** 2 * CF_MODULUS_PA * I_rod) / (L_tot ** 2)
    P_cr_bay = (_m.pi ** 2 * CF_MODULUS_PA * I_rod) / (L_bay ** 2)
    buckling_boost = P_cr_bay / P_cr_unbraced

    # Actual/estimated moving masses (g)
    pm = printed_masses_g or {}
    m_root_g = pm.get("cam_arm_hyper_root", 34.0)
    m_rings_g = sum(pm.get(f"cam_arm_hyper_ring_{i}", 4.5) for i in (1, 2, 3))
    m_tip_g = pm.get("cam_arm_hyper_tip", 24.0)
    m_hardware_boom_g = 12.0   # 3x M3x16 + nuts + 12x mini zip ties + M4 hardware portion
    m_webcam_g = 90.0          # conservative USB webcam (Logitech QuickCam / EMEET C960)
    m_esp32_g = 15.0           # AI-Thinker ESP32-CAM

    m_boom_no_cam_g = m_root_g + m_3rods_g + m_rings_g + m_tip_g + m_hardware_boom_g

    # Numerical integration of bending deflection & peak rod axial compression at worst-case horizontal (pitch=0 deg)
    # Boom axis z from 0 (root seat) to H_total (tip seat)
    n_pts = 1000
    H_m = HYPER_H_TOTAL * 1e-3
    r0_m = HYPER["r_root"] * 1e-3
    r1_m = HYPER["r_tip"] * 1e-3
    x0, y0 = r0_m, 0.0
    x1, y1 = r1_m * _m.cos(_dphi_rad), r1_m * _m.sin(_dphi_rad)
    g = 9.81
    F_tip_N = ((m_tip_g + m_webcam_g) * 1e-3) * g
    w_dist_N_m = ((m_3rods_g + m_rings_g) * 1e-3) * g / H_m

    delta_m = 0.0
    max_rod_comp_N = 0.0
    z_peak_comp_mm = 0.0
    dz = H_m / (n_pts - 1)
    for k in range(n_pts):
        t = k / (n_pts - 1)
        z_m = t * H_m
        rem = H_m - z_m
        r_z = _m.hypot((1.0 - t) * x0 + t * x1, (1.0 - t) * y0 + t * y1)
        I_z = 1.5 * A_rod * (r_z ** 2) + 3.0 * I_rod
        M_z = F_tip_N * (rem + 0.020) + 0.5 * w_dist_N_m * (rem ** 2)
        # Worst-case single-rod compressive force at radius r_z (conservative 1-rod-down orientation = M / (1.5*r_z))
        F_comp = M_z / (1.5 * r_z)
        if F_comp > max_rod_comp_N:
            max_rod_comp_N = F_comp
            z_peak_comp_mm = z_m * 1000.0
        w_trap = 0.5 if k in (0, n_pts - 1) else 1.0
        delta_m += w_trap * (M_z * rem / (CF_MODULUS_PA * I_z)) * dz

    buckling_sf = P_cr_bay / max_rod_comp_N

    # Worst-case horizontal pitch torque about pitch axis (pitch = 0 deg)
    # Lever arms from pitch pivot (Z_boom = 0):
    L_root_m = 0.028
    L_rods_m = (HYPER_Z_ROOT_SEAT + 0.5 * HYPER_H_TOTAL) * 1e-3     # 0.273 m
    L_tip_m = (HYPER_Z_TIP_SEAT + 0.005) * 1e-3                     # 0.527 m
    L_cam_m = (HYPER_Z_TIP_SEAT + 0.025) * 1e-3                     # 0.547 m (webcam CG)

    tau_Nm_webcam = g * (
        (m_root_g + 8.0) * 1e-3 * L_root_m
        + (m_3rods_g + m_rings_g + 4.0) * 1e-3 * L_rods_m
        + m_tip_g * 1e-3 * L_tip_m
        + m_webcam_g * 1e-3 * L_cam_m
    )
    tau_kgf_cm_webcam = tau_Nm_webcam / 0.0980665

    tau_Nm_esp32 = g * (
        (m_root_g + 8.0) * 1e-3 * L_root_m
        + (m_3rods_g + m_rings_g + 4.0) * 1e-3 * L_rods_m
        + m_tip_g * 1e-3 * L_tip_m
        + m_esp32_g * 1e-3 * (L_tip_m - 0.015)
    )
    tau_kgf_cm_esp32 = tau_Nm_esp32 / 0.0980665

    return {
        "rod_tilt_deg": round(HYPER_TILT_DEG, 3),
        "hyperboloid_waist_r_mm": round(HYPER_R_MIN, 2),
        "hyperboloid_waist_z_boom_mm": round(HYPER_Z_WAIST, 1),
        "exposed_span_mm": round(HYPER_H_SPAN, 2),
        "bay_length_slant_mm": round(L_bay * 1000.0, 2),
        "pivot_to_camera_deck_mm": round(HYPER_Z_TIP_SEAT + TIP_HEAD["deck_t"], 2),
        "cf_rods_3x_mass_g": round(m_3rods_g, 2),
        "boom_mass_excl_camera_g": round(m_boom_no_cam_g, 1),
        "euler_buckling_unbraced_500mm_N": round(P_cr_unbraced, 2),
        "euler_buckling_single_bay_N": round(P_cr_bay, 2),
        "euler_buckling_boost_x": round(buckling_boost, 1),
        "worst_rod_comp_load_90g_cam_N": round(max_rod_comp_N, 2),
        "worst_rod_comp_z_mm": round(z_peak_comp_mm, 1),
        "euler_buckling_safety_factor": round(buckling_sf, 1),
        "cantilever_tip_deflection_90g_cam_mm": round(delta_m * 1000.0, 3),
        "worst_horiz_torque_90g_webcam_Nm": round(tau_Nm_webcam, 3),
        "worst_horiz_torque_90g_webcam_kgf_cm": round(tau_kgf_cm_webcam, 2),
        "servo_torque_sf_7v4_webcam": round(SERVO["stall_kgf_cm_7v4"] / tau_kgf_cm_webcam, 2),
        "servo_torque_sf_6v0_webcam": round(SERVO["stall_kgf_cm_6v0"] / tau_kgf_cm_webcam, 2),
        "worst_horiz_torque_esp32cam_kgf_cm": round(tau_kgf_cm_esp32, 2),
        "servo_torque_sf_7v4_esp32cam": round(SERVO["stall_kgf_cm_7v4"] / tau_kgf_cm_esp32, 2),
    }
