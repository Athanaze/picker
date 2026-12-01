"""Design parameters for the modular 3K carbon-fiber camera mast kit.

All lengths in mm, angles in degrees. Plain Python (no FreeCAD import) so that the FreeCAD CAD
builder, trimesh/PrusaSlicer verifier, and Blender studio renderer all share one source of truth.

Target hardware:
  - Carbon-fiber tubes: 14.0 mm OD x 12.0 mm ID x 500 mm (1.0 mm wall, 3K roll-wrapped; 6 pcs on hand)
  - Cameras: EMEET C960 / PIXY 2K (1/4"-20 UNC tripod mount) and 32x32 mm UVC module (27 mm M2 square)
  - Fasteners: M3 socket-head cap screws + DIN 934 M3 hex nuts (M4 or M3 bolts for the base flange)
  - Simulator reference (raspberry-harvest-sim QuadrupedBase.ts & WheeledBase.ts):
      MAST_CAM_LOCAL_OFFSET = [-0.132, 0.575, 0.072] m
      MAST_CAM_LOOK_TARGET  = [ 0.200, 0.180,-0.040] m
      -> downward camera pitch = 48.43 deg
      -> camera height = 535.5 mm above deck (530 mm above SO-101 arm base)
      -> camera height = 915 mm (LeRover-4WD) to 935-1015 mm (AgriPup-Q12) above ground
"""
import math

DESIGN_DATE = "2026-12-01"

# ------------------------------------------------------------------------------------------
# Carbon-fiber tube stock (14 x 12 x 500 mm, 3K roll-wrapped, 6 tubes = 3.0 m total)
TUBE_OD = 14.0              # nominal outer diameter (typical 3K roll-wrapped tolerance +/-0.15 mm)
TUBE_ID = 12.0              # nominal inner diameter (1.0 mm wall)
TUBE_LEN = 500.0            # length of one tube section
TUBE_QTY = 6                # total tubes on hand

# Fit clearances (tune after printing cf_mast_fit_gauge.stl on your real tubes)
CLAMP_BORE_CLEARANCE = 0.20  # +0.20 mm nominal slip fit -> 14.20 mm bore before tightening M3 bolts
CLAMP_BORE_D = TUBE_OD + CLAMP_BORE_CLEARANCE   # 14.20 mm
SPIGOT_CLEARANCE = 0.35      # 11.65 mm OD inside 12.0 mm nominal CF ID (slides cleanly even in tight tubes)
SPIGOT_OD = TUBE_ID - SPIGOT_CLEARANCE          # 11.65 mm

# ------------------------------------------------------------------------------------------
# Shared split pinch-clamp geometry (printed vertically -> continuous XY perimeter hoop strength)
SLEEVE_WALL = 3.2            # 8 perimeters at 0.4 mm nozzle (strong, elastic PETG clamping)
SLEEVE_OD = CLAMP_BORE_D + 2.0 * SLEEVE_WALL    # 20.60 mm
SLEEVE_R = SLEEVE_OD / 2.0                      # 10.30 mm
BORE_R = CLAMP_BORE_D / 2.0                     # 7.10 mm

SPLIT_GAP = 2.2              # pinch gap width (closes smoothly by 0.2-0.6 mm without bottoming out)
EAR_THICK = 6.0              # thickness of each pinch ear (Y direction) -> 14.2 mm across both ears
EAR_HALF_Y = SPLIT_GAP / 2.0 + EAR_THICK        # 7.10 mm
EAR_BOLT_OFFSET = 4.2        # bolt centerline offset outside SLEEVE_R -> X = 14.50 mm (clears M3 SHCS head)
EAR_BOLT_X = SLEEVE_R + EAR_BOLT_OFFSET         # 14.50 mm
EAR_OUTER_X = EAR_BOLT_X + 5.0                  # 19.50 mm (5.0 mm meat beyond bolt center)
EAR_FILLET_R = 2.2           # smooth vertical root/corner fillets
RIM_CHAMFER = 0.6            # top/bottom bore lead-in chamfer (prevents elephant-foot snagging)

# M3 pinch fastener geometry (ISO 4762 M3 x 16 SHCS + DIN 934 M3 hex nut)
M3_CLEAR_D = 3.4             # clearance bore (with 45-deg teardrop roof for zero-support horizontal print)
M3_NUT_AF = 5.75             # DIN 934 M3 hex nut (5.50 mm nominal) + 0.25 mm print clearance
M3_NUT_DEPTH = 2.8           # pocket depth (leaves 3.2 mm solid PETG behind nut in compression)
M3_SCREW_LEN = 16.0          # M3 x 16 mm (11.4 mm ear span + 2.4 mm nut = 13.8 mm -> 2.2 mm spare)

# ------------------------------------------------------------------------------------------
# Simulator mast target geometry (QuadrupedBase.ts & WheeledBase.ts)
SIM_MAST_OFFSET_M = (-0.132, 0.575, 0.072)
SIM_MAST_TARGET_M = (0.200, 0.180, -0.040)
_dx = SIM_MAST_TARGET_M[0] - SIM_MAST_OFFSET_M[0]
_dy = SIM_MAST_TARGET_M[1] - SIM_MAST_OFFSET_M[1]
_dz = SIM_MAST_TARGET_M[2] - SIM_MAST_OFFSET_M[2]
SIM_PITCH_DOWN_DEG = math.degrees(math.atan2(-_dy, math.hypot(_dx, _dz)))  # 48.43 deg
SIM_DECK_CAM_HEIGHT_MM = 535.5
SIM_ARM_BASE_CAM_HEIGHT_MM = 530.0
SIM_GROUND_ROVER_CAM_HEIGHT_MM = 915.0
SIM_GROUND_QUADRUPED_CAM_HEIGHT_MM = 935.0

# ------------------------------------------------------------------------------------------
# Part 1: Inline tube-to-tube coupler (cf_mast_coupler)
COUPLER = {
    "engage": 40.0,          # tube insertion depth per side (2.86 x tube OD -> stiff, zero wobble)
    "stop_h": 4.0,           # central axial stop hub height (total height = 84.0 mm)
    "stop_bore_d": 12.0,     # central stop inner bore (1.0 mm full CF wall seats; clears Ø11.65 spigot)
    "stop_arc_deg": 240.0,   # back-side 240-deg stop arc (open on split side so clamp closes freely)
    "bolt_zs": (10.0, 29.0, 55.0, 74.0),   # 2 bolts on lower socket + 2 bolts on upper socket
    "notch_z": 42.0,         # center of 45-deg diamond ear-decoupling notch
    "notch_half_h": 4.5,     # half-height of diamond notch in ears (45 deg slopes -> 0 supports)
}
COUPLER_TOTAL_H = 2.0 * COUPLER["engage"] + COUPLER["stop_h"]  # 84.0 mm

# Part 1b: Optional horizontal-printed axial internal alignment spigot (cf_mast_spigot)
SPIGOT = {
    "od": SPIGOT_OD,         # 11.65 mm
    "id": 5.0,               # hollow bore (3.32 mm wall; lightweight + thin wire pass-through)
    "length": 64.0,          # 30 mm into lower tube + 4 mm hub + 30 mm into upper tube
    "chamfer": 1.6,          # 45-deg tapered noses on both ends for effortless tube insertion
    "bed_flat": 1.7,         # 45-deg chamfered bottom chord -> 0 mm2 overhangs > 45 deg, zero supports
}

# ------------------------------------------------------------------------------------------
# Part 2: Heavy-duty gusseted mast base mount (cf_mast_base)
BASE = {
    "flange_w": 62.0,        # square footprint 62 x 62 mm
    "flange_r": 6.0,         # corner fillet radius
    "flange_t": 6.0,         # solid mounting flange thickness
    "seat_z": 8.0,           # internal tube seat height above bottom face (8.0 mm solid floor under tube)
    "drain_d": 6.0,          # center drain / push-out / wire pass-through hole
    "engage": 50.0,          # deep 50 mm socket (3.57 x OD -> zero base rock on tall 1.0-1.5 m masts)
    "sleeve_wall": 3.7,      # extra heavy base collar wall -> OD 21.60 mm
    "split_start_z": 14.0,   # solid unsplit locating collar Z=8..14, split pinch clamp Z=14..58
    "bolt_zs": (27.0, 47.0), # 2 x M3 x 16 pinch bolts
    "mount_hole_d": 4.4,     # M4 clearance (also fits M3 + washer)
    # 4 corners on 44x44 mm square (deck/bench/wood) + 2 centerline holes on Y (single 2020 extrusion!)
    "mount_holes": [(-22.0, -22.0), (22.0, -22.0), (-22.0, 22.0), (22.0, 22.0), (0.0, -22.0), (0.0, 22.0)],
    # 3 heavy buttress gussets on the solid back side (clear of all 6 holes AND clear of split flex!)
    "gusset_angles": (120.0, 180.0, 240.0),
    "gusset_thick": 5.0,
    "gusset_outer_r": 27.5,  # reaches near flange edge without clipping bolt heads
    "gusset_top_z": 44.0,
}
BASE_TOTAL_H = BASE["seat_z"] + BASE["engage"]  # 58.0 mm

# ------------------------------------------------------------------------------------------
# Part 3: Rigid simulator-matched 48.4 deg camera head (cf_mast_camera_head)
CAM_PLATE_W = 38.0           # width (Y) of camera bearing pad (fits EMEET C960, PIXY 2K, 32x32 UVC)
CAM_PLATE_T = 5.0            # rigid platform thickness
TRIPOD_SLOT_W = 6.8          # 1/4"-20 UNC (6.35 mm) clearance slot width
TRIPOD_SLOT_L = 14.0         # elongated slot length (slide camera to balance CG & clear USB cable)
UVC_M2_SQ = 27.0             # 32x32 mm UVC module M2 hole pitch (matches fsr_usb_ch32x035/mechanical)
UVC_M2_PILOT_D = 1.8         # M2 self-tapping pilot hole diameter

CAM_HEAD = {
    "height": 40.0,          # pass-through split clamp height (slides anywhere along top tube!)
    "bolt_zs": (10.0, 30.0), # 2 x M3 x 16 pinch bolts on rear (-X) side
    "pitch_deg": SIM_PITCH_DOWN_DEG,   # 48.43 deg downward pitch (underside = 41.57 deg from vertical -> 0 supports!)
    "plate_top_x": 20.0,     # X of sloped top face at Z = height (clears tube extending upward)
    "plate_w": CAM_PLATE_W,  # 38.0 mm
    "plate_t": CAM_PLATE_T,  # 5.0 mm
    "cheek_t": 4.5,          # two side gusset cheeks (leave 29 mm open bay for 1/4"-20 thumbscrew!)
    "tie_slot": (3.2, 2.0),  # rear USB cable zip-tie slot
}

# ------------------------------------------------------------------------------------------
# Part 4: Adjustable 0-60 deg dual-M3 locking tilt clevis (cf_mast_camera_tilt_clamp + plate)
TILT = {
    "clamp_h": 36.0,         # pass-through split clamp height
    "clamp_bolt_zs": (9.0, 27.0),
    "ear_gap": 13.0,         # gap between clevis ears (Y = -6.5..+6.5)
    "ear_t": 5.0,            # thickness of each clevis ear (Y = +/-6.5..+/-11.5)
    "pivot_xz": (27.0, 27.0),  # pivot center in clamp XZ frame
    "lock_local_xz": (4.0, -13.4),  # lock bolt in plate local frame at 0 deg (R = 13.98 mm below pivot!)
    "arc_r": math.hypot(4.0, -13.4),
    "tilt_min_deg": 0.0,     # 0 deg = level (ideal for upright PIXY 2K gimbal webcam)
    "tilt_max_deg": 60.0,    # 60 deg = steep downward pitch (48.4 deg simulator angle in sweet spot)
    "arc_slot_w": 3.5,       # M3 locking bolt arc slot width
    "ear_outer_r": 5.6,      # boss radius around pivot and arc endpoints (clears plate by >= 1.9 mm!)
    "tongue_w": 12.4,        # 0.30 mm clearance per side inside 13.0 mm clevis gap
    "plate_x0": -6.0,        # rear edge of camera platform in plate local frame (pivot at X=0)
    "plate_x1": 49.0,        # front edge of camera platform (55 mm long x 38 mm wide)
    "plate_z_bot": 7.5,      # underside of camera platform above pivot axis (clears ears by >= 1.9 mm!)
    "plate_t": CAM_PLATE_T,  # 5.0 mm (top face at Z = +12.5 mm above pivot)
    "slot_center_x": 34.0,   # 1/4"-20 slot center (clears tongue & clevis ears even with Ø20 knob at 60 deg!)
    "uvc_center_x": 34.0,    # 27 mm M2 square center (holes at X = 20.5 & 47.5, Y = +/-13.5)
    "clevis_bolt_len": 25.0, # 2 x M3 x 25 SHCS + 2 x M3 hex nuts (23 mm ear-to-ear span)
}

# ------------------------------------------------------------------------------------------
# Part 5: Fast calibration fit gauge (cf_mast_fit_gauge)
FIT_GAUGE = {
    "od_steps": (0.05, 0.15, 0.25, 0.35),   # bore clearances over 14.0 mm tube OD
    "id_pegs": (11.65, 11.80),              # spigot OD test pegs for 12.0 mm tube ID
    "bar_h": 5.0,                           # fast calibration print (~15 min modern / ~45 min conservative)
    "peg_h": 6.0,                           # hollow peg height above top face
    "peg_bore_d": 7.4,                      # hollow peg bore for faster print
    "bar_w": 24.0,                          # Y width (bores at Y=+2.5, crisp embossed labels at Y=-8.0)
    "bore_y": 2.5,
    "label_y": -8.2,
    "pitch_x": 19.5,                        # spacing between OD bores
    "peg_pitch_x": 16.0,                    # spacing between ID pegs
    "label_depth": 0.6,
}

# ------------------------------------------------------------------------------------------
# Part 6: Snap-on USB cable routing clip (cf_mast_cable_clip)
CABLE_CLIP = {
    "bore_d": 13.90,         # light 0.10 mm elastic preload on 14.0 mm CF tube (PETG)
    "wall": 2.4,             # spring C-clip wall thickness
    "height": 12.0,          # axial clip height
    "wrap_deg": 245.0,       # wraps 245 deg around tube (115 deg snap opening on +X)
    "cable_d": 5.2,          # fits standard 3.5-5.2 mm webcam USB cables
    "cable_wall": 2.2,
    "cable_slot": 3.2,       # flexible side-entry snap gate for USB cable
    "tie_slot": (3.0, 1.8),  # optional 2.5 mm zip-tie slot for dual-cable bundling
}

# ------------------------------------------------------------------------------------------
# Derived mast height stack calculations (mm)
def mast_stack_summary():
    """Return exact assembled mast heights for 1, 2, and 3 x 500 mm CF tubes."""
    # Rigid head plate center sits at Z = 20 mm on a 40 mm collar; webcam lens is ~30 mm above tripod base
    # along normal (+0.664 Z) -> ~+20 mm above plate center -> ~flush (+0..+10 mm) with collar top.
    # For a standard webcam (EMEET C960 / PIXY 2K, tripod thread to optical center ~32 mm):
    lens_above_plate_center_z = 32.0 * math.cos(math.radians(CAM_HEAD["pitch_deg"]))  # ~21.2 mm
    # When clamped flush at top of tube (full 40 mm engagement), plate center is 20 mm below tube top:
    lens_offset_from_tube_top = lens_above_plate_center_z - (CAM_HEAD["height"] / 2.0)  # ~+1.2 mm
    # With 28 mm engagement (still 2x OD, both bolts engaged on tube), lens sits +13.2 mm above tube top;
    # with tilt clevis at 0 deg (PIXY 2K), plate top is Z=36 mm -> lens ~+32 mm above tube top.
    rows = []
    for n_tubes in (1, 2, 3):
        n_couplers = n_tubes - 1
        tube_top_z = BASE["seat_z"] + n_tubes * TUBE_LEN + n_couplers * COUPLER["stop_h"]
        rows.append({
            "tubes": n_tubes,
            "couplers": n_couplers,
            "tube_top_mm": round(tube_top_z, 1),
            "cam_rigid_flush_mm": round(tube_top_z + lens_offset_from_tube_top, 1),
            "cam_tilt_upright_mm": round(tube_top_z + 32.0, 1),
            "adjustable_range_mm": (round(BASE_TOTAL_H + 60.0, 1), round(tube_top_z + 15.0, 1)),
            "spare_tubes_left": TUBE_QTY - n_tubes,
        })
    return rows
