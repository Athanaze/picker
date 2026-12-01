"""Design parameters for the 3D-printable 3K carbon-fiber elevated rover cage.

All lengths in mm, angles in degrees. Plain Python (no FreeCAD import) so that the FreeCAD CAD
builder, trimesh/manifold3d/PrusaSlicer verifier, and Blender studio renderer share one source
of truth.

Target hardware:
  - Carbon-fiber tubes: 14.0 mm OD x 12.0 mm ID x 500 mm (1.0 mm wall, 3K roll-wrapped; 6 pcs on hand)
  - Mobile chassis: Absima "Hot Shot" 1:10 4WD RC buggy (~380-400 x 255-276 mm, wheelbase 270-293 mm,
    upper deck/standoff mount plane ~95-110 mm above ground, inner steering track ~158-179 mm)
  - Robotic arm: LeRobot SO-101 Follower Arm (official base_so101_v2.stl: 87.0 x 110.92 mm footprint,
    4x M4/M5 mounting holes at (-34.47, +/-31.75) and (+35.31, +/-27.78) mm from base center)
  - Companion kit: ../camera_mast/ (reuses cf_mast_fit_gauge, cf_mast_base, cf_mast_coupler,
    cf_mast_camera_head / tilt clevis, and cf_mast_cable_clip with zero modification)
  - Corridor cameras: front & rear AI-Thinker ESP32-CAM (OV2640) matching hardware/corridor_buggy/
  - Simulator reference (raspberry-harvest-sim WheeledBase.ts & types/sim.ts):
      LeRover-4WD SO-101 arm base plane = 385 mm above ground (340 mm body + 45 mm mount)
      Mast camera height = 530 mm above arm base (~915 mm above ground), 48.43 deg downward pitch
"""
import math

DESIGN_DATE = "2026-12-01"

# ------------------------------------------------------------------------------------------
# Carbon-fiber tube stock (14 x 12 x 500 mm, 3K roll-wrapped, 6 tubes = 3,000 mm total)
TUBE_OD = 14.0               # nominal outer diameter (+/-0.15 mm typical 3K tolerance)
TUBE_ID = 12.0               # nominal inner diameter (1.0 mm wall)
TUBE_LEN = 500.0             # uncut stock tube length
TUBE_QTY = 6                 # total tubes on hand

# Shared CF-safe split pinch-clamp tolerances (identical to ../camera_mast/src/params.py!)
CLAMP_BORE_CLEARANCE = 0.20  # +0.20 mm slip fit -> 14.20 mm bore (tune via cf_mast_fit_gauge.stl)
CLAMP_BORE_D = TUBE_OD + CLAMP_BORE_CLEARANCE   # 14.20 mm
BORE_R = CLAMP_BORE_D / 2.0                     # 7.10 mm

SLEEVE_WALL = 3.2            # standard collar wall -> OD 20.60 mm (8 perimeters at 0.4 mm nozzle)
SLEEVE_OD = CLAMP_BORE_D + 2.0 * SLEEVE_WALL    # 20.60 mm
SLEEVE_R = SLEEVE_OD / 2.0                      # 10.30 mm

CORNER_SLEEVE_WALL = 3.6     # extra heavy structural corner pillar wall -> OD 21.40 mm
CORNER_SLEEVE_OD = CLAMP_BORE_D + 2.0 * CORNER_SLEEVE_WALL  # 21.40 mm
CORNER_SLEEVE_R = CORNER_SLEEVE_OD / 2.0        # 10.70 mm

MAST_COLLAR_WALL = 3.4       # top-deck integrated mast collar wall -> OD 21.00 mm
MAST_COLLAR_OD = CLAMP_BORE_D + 2.0 * MAST_COLLAR_WALL      # 21.00 mm
MAST_COLLAR_R = MAST_COLLAR_OD / 2.0            # 10.50 mm

SPLIT_GAP = 2.2              # pinch gap width (closes smoothly by 0.2-0.6 mm without crushing CF)
EAR_THICK = 6.0              # thickness of each pinch ear -> 14.2 mm across both ears
EAR_HALF_Y = SPLIT_GAP / 2.0 + EAR_THICK        # 7.10 mm
EAR_BOLT_OFFSET = 4.2        # bolt center outside sleeve OD (clears ISO 4762 M3 SHCS head)
EAR_FILLET_R = 2.2
RIM_CHAMFER = 0.6

# Fasteners (ISO 4762 M3 x 16 SHCS + DIN 934 M3 hex nuts; M4 for SO-101 & chassis/mast base)
M3_CLEAR_D = 3.4             # clearance bore (45-deg teardrop roof on horizontal bores)
M3_NUT_AF = 5.75             # DIN 934 M3 hex nut (5.50 mm nominal + 0.25 mm print clearance)
M3_NUT_DEPTH = 2.8           # recessed captive nut pocket depth
M3_SCREW_LEN = 16.0          # M3 x 16 mm SHCS for all pinch clamps, clevis pins & corner flanges
M4_CLEAR_D = 4.4             # M4 clearance (also fits M3 + fender washer)

# ------------------------------------------------------------------------------------------
# Global Cage Frame Layout (mm; +X forward, +Y left, -Y right toward berry row, +Z up)
PILLAR_X = 87.0              # 4 vertical corner pillars at X = +/-87.0 mm (174.0 mm pitch)
PILLAR_Y = 58.0              # 4 vertical corner pillars at Y = +/-58.0 mm (116.0 mm pitch)
PILLAR_LEN = 250.0           # primary cut: 2 x 500 mm tubes cut in half -> 4 x 250 mm pillars!

# Corner positions & Z rotations for the single symmetric corner node (0/90/180/270 deg)
# Local corner part has inward clevis lugs along -X & -Y, and outward pinch ears at +45 deg.
CORNER_PLACEMENTS = (
    ("FL", +PILLAR_X, +PILLAR_Y, 0.0),      # lugs -X (left side), -Y (front); ear +45 deg
    ("RL", -PILLAR_X, +PILLAR_Y, 90.0),     # lugs -Y (rear), +X (left side); ear +135 deg
    ("RR", -PILLAR_X, -PILLAR_Y, 180.0),    # lugs +X (right side), +Y (rear); ear -135 deg
    ("FR", +PILLAR_X, -PILLAR_Y, 270.0),    # lugs +Y (front), -X (right side); ear -45 deg
)

# Vertical height stack (Z = 0 at underside of cage_bottom_deck)
BOTTOM_DECK_T = 6.0          # Z = 0.0 .. 6.0 mm
CORNER_FLANGE_T = 6.0        # solid flange thickness on foot & top nodes
CORNER_FOOT_H = 46.0         # Z = 6.0 .. 52.0 mm (tube floor at Z = 12.0, 40.0 mm engagement)
CORNER_TOP_H = 44.0          # Z = 224.0 .. 268.0 mm (tube ceiling at Z = 262.0, 38.0 mm engagement)
TOP_DECK_T = 5.0             # Z = 268.0 .. 273.0 mm (smooth top SO-101 surface at Z = 273.0 mm!)

Z_LEG_BOT = BOTTOM_DECK_T + CORNER_FLANGE_T               # 12.0 mm
Z_LEG_TOP = Z_LEG_BOT + PILLAR_LEN                        # 262.0 mm
Z_TOP_NODE_TOP = Z_LEG_TOP + CORNER_FLANGE_T              # 268.0 mm
Z_TOP_DECK_TOP = Z_TOP_NODE_TOP + TOP_DECK_T              # 273.0 mm (exact cage elevation!)

# Buggy deck reference height (Absima Hot Shot upper chassis deck / standoffs above ground)
BUGGY_DECK_HEIGHT_MM = 100.0                              # typical 95-110 mm
ARM_BASE_GROUND_HEIGHT_MM = BUGGY_DECK_HEIGHT_MM + Z_TOP_DECK_TOP  # ~374 mm (sim LeRover = 385 mm!)

# Dual-point vertical camera mast axis (passes through cage_top_deck collar into cf_mast_base below!)
MAST_X = -68.0               # rear-center (symmetric weight balance, clear of SO-101 & rear feet!)
MAST_Y = 0.0
CF_MAST_BASE_SEAT_Z = 8.0    # matches ../camera_mast/src/params.py BASE["seat_z"]
CF_MAST_BASE_HOLES = [(-22.0, -22.0), (22.0, -22.0), (-22.0, 22.0), (22.0, 22.0), (0.0, -22.0), (0.0, 22.0)]
CF_MAST_COUPLER_STOP_H = 4.0
CF_MAST_COUPLER_ENGAGE = 40.0

# ------------------------------------------------------------------------------------------
# Part 1 & 2: Corner nodes (cage_corner_foot & cage_corner_top — single design x4, 0/90/180/270 deg)
CORNER = {
    "flange_w": 44.0,        # 44 x 44 mm square flange (X, Y in -22..+22 mm)
    "flange_r": 4.0,         # corner fillet radius
    "flange_t": CORNER_FLANGE_T,  # 6.0 mm
    "drain_d": 6.0,          # center drain / tube push-out hole
    "split_start_z": 10.0,   # solid unsplit locating collar Z=6..10, elastic split clamp above Z=10
    "foot_h": CORNER_FOOT_H, # 46.0 mm (40 mm vertical tube socket)
    "foot_bolt_zs": (20.0, 37.0),
    "top_h": CORNER_TOP_H,   # 44.0 mm (38 mm vertical tube socket)
    "top_bolt_zs": (19.0, 35.0),
    # 3x M3 flange holes on 32x32 mm right-triangle (symmetric across +45 deg ear plane, wide open!)
    "mount_holes": [(-16.0, -16.0), (-16.0, 16.0), (16.0, -16.0)],
    # 2 orthogonal M3 clevis lugs at -X and -Y for pinning diagonal CF struts or horizontal rails!
    "lug_pin_offset": 18.0,  # pin center at (-18, 0, 14) and (0, -18, 14) in local frame
    "lug_pin_z": 14.0,       # 8.0 mm above flange top -> clears R=5.5 mm clevis fork across 0..90 deg!
    "lug_thick": 5.4,        # 0.30 mm clearance per side inside 6.0 mm cage_tube_clevis fork
    "lug_cap_r": 5.5,        # rounded lug end radius around M3 pin
    # Diagonal buttress rib at -135 deg (clears (-16, -16) M3 head!)
    "buttress_r": 16.5,
    "buttress_top_z": 36.0,
    "buttress_t": 4.5,
}

# ------------------------------------------------------------------------------------------
# Part 3: Structural top SO-101 platform (cage_top_deck — fits 250x210 AND 350x350 beds!)
# Official SO-101 base_so101_v2.stl geometry (verified from URDF mesh):
#   Footprint: 87.0 mm (front-back) x 110.92 mm (width), geometric center at URDF (+21.14, 0.0) mm
#   4 mounting holes relative to geometric center:
#     Rear pair:  (-34.47, +/-31.75) mm -> R = 46.86 mm, theta = +/-42.65 deg from -X
#     Front pair: (+35.31, +/-27.78) mm -> R = 44.93 mm, theta = +/-38.20 deg from +X
#   All 4 orientations (0 deg forward, +/-90 deg berry row, 180 deg rear) land on the EXACT SAME
#   4 quadrant arc-slots at R = 45.9 mm, theta = 37..53 deg (5.0 mm wide for M4 bolts + washers)!
SO101_CENTER_X = 30.0        # clears all 4 corner towers in ALL FOUR 90-deg orientations!
SO101_CENTER_Y = 0.0
SO101_SLOT_R = 45.9
SO101_SLOT_W = 6.2           # clears exact R=44.93..46.86 M4 holes in 0/90/-90/180 deg with Ø9-12 mm washers!
SO101_SLOT_ANG0 = 37.0
SO101_SLOT_ANG1 = 53.0

TOP_DECK = {
    "length": 220.0,         # X = -110 .. +110 mm (fits 250 x 210 mm Prusa bed easily!)
    "width": 190.0,          # Y = -95 .. +95 mm (clears 210 mm bed Y by 20 mm!)
    "corner_r": 10.0,
    "plate_t": TOP_DECK_T,   # 5.0 mm solid deck + 11.0 mm ribs = 16.0 mm rigid torsion box!
    "rib_h": 11.0,           # 11.0 mm deep stiffening ribs underneath (total rib depth Z=5..16 mm)
    "rib_t": 4.0,            # 4.0 mm thick stiffening ribs
    # Rear integrated pass-through camera mast pinch collar (extending downward beneath top deck!)
    "mast_collar_h": 38.0,   # Z_print = 0..38 mm (6 mm solid deck + 32 mm split pinch clamp!)
    "mast_split_z": 8.0,     # solid unsplit deck Z=0..6 + 2 mm collar root -> zero deck weakening
    "mast_bolt_zs": (16.0, 30.0),
    # Cable pass-through slot directly behind SO-101 Waveshare PCB
    "cable_slot_x": -19.0,
    "cable_slot_w": 26.0,    # Y span
    "cable_slot_l": 11.0,    # X span
    # Accessory / harvest-bin M3 mounting grid (clear of SO-101, corner pads, ribs & mast collar)
    "acc_holes": [
        (-42.0, -76.0), (-42.0, -56.0), (-42.0, 56.0), (-42.0, 76.0),
        (-22.0, -76.0), (-22.0, -56.0), (-22.0, 56.0), (-22.0, 76.0),
        (96.0, -24.0), (96.0, 0.0), (96.0, 24.0),
        (-96.0, -26.0), (-96.0, 26.0),
    ],
    # Perimeter zip-tie cable-management slots (slot_len x slot_w, centered at x, y, along_x)
    "tie_slots": [
        (0.0, -86.0, 8.0, 3.0), (0.0, 86.0, 8.0, 3.0),
        (60.0, -86.0, 8.0, 3.0), (60.0, 86.0, 8.0, 3.0),
        (-56.0, -26.0, 3.0, 8.0), (-56.0, 26.0, 3.0, 8.0),
    ],
}

# ------------------------------------------------------------------------------------------
# Part 4: Universal Absima Hot Shot adapter lower baseplate (cage_bottom_deck)
BOTTOM_DECK = {
    "length": 224.0,         # X = -112 .. +112 mm (well inside 270-293 mm buggy wheelbase & 250 mm bed!)
    "width": 160.0,          # Y = -80 .. +80 mm (clears 255 mm buggy front tires at full steering lock!)
    "corner_r": 8.0,
    "plate_t": BOTTOM_DECK_T,  # 6.0 mm solid structural baseplate
    # Universal chassis M3/M4 mounting slots: (x0, y0, x1, y1, width)
    "chassis_slots": [
        (-24.0, -24.0, 14.0, -24.0, M4_CLEAR_D),
        (-24.0, +24.0, 14.0, +24.0, M4_CLEAR_D),
        (34.0, -24.0, 72.0, -24.0, M4_CLEAR_D),
        (34.0, +24.0, 72.0, +24.0, M4_CLEAR_D),
        (-24.0, -46.0, 14.0, -46.0, M4_CLEAR_D),
        (-24.0, +46.0, 14.0, +46.0, M4_CLEAR_D),
        (24.0, -34.0, 24.0, +34.0, M4_CLEAR_D),   # transverse center slot
        (-34.0, -32.0, -34.0, +32.0, M4_CLEAR_D), # transverse mid-rear slot
    ],
    # Central Velcro battery / ballast strap cutouts (22 x 4.5 mm)
    "strap_slots": [
        (4.0, -35.0, 22.0, 4.5), (4.0, +35.0, 22.0, 4.5),
        (48.0, -35.0, 22.0, 4.5), (48.0, +35.0, 22.0, 4.5),
    ],
    # Front (+X) & Rear (-X) AI-Thinker ESP32-CAM (OV2640) corridor-camera M3 mount holes (clear of cf_mast_base!)
    "esp32_cam_holes": [
        (105.0, -14.0), (105.0, +14.0),
        (-105.0, -14.0), (-105.0, +14.0),
    ],
    "esp32_cam_tie_slots": [
        (105.0, 0.0, 3.5, 10.0),
        (-105.0, 0.0, 3.5, 10.0),
    ],
}

# ------------------------------------------------------------------------------------------
# Part 5: Axial CF strut rod-end clevis clamp (cage_tube_clevis — zero-support diagonal/horizontal CF!)
TUBE_CLEVIS = {
    "fork_gap": 6.0,         # clears 5.4 mm corner lug by 0.30 mm per side
    "fork_ear_t": 5.0,       # 16.0 mm total fork width (Y = -8.0..+8.0; 2.5 mm solid wall behind M3 nut)
    "fork_half_x": 5.5,      # X = -5.5..+5.5 mm
    "pin_z": 5.5,            # M3 pin center height above fork bottom tip (clears flange by 2.5 mm!)
    "tip_chamfer": 2.0,      # 45-deg bottom chamfer on fork ears -> 0.0 mm2 overhangs > 45 deg!
    "gable_start_z": 12.0,   # 6.5 mm above pin -> 1.0 mm full radial clearance around R=5.5 mm lug across 0..80 deg!
    "seat_z": 17.0,          # solid 2.0 mm floor above 45-deg gable (Z=15) -> pin_to_seat = 11.5 mm!
    "engage": 28.0,          # 28 mm deep Ø14.20 mm split pinch socket (2.0 x OD)
    "split_start_z": 20.0,
    "ear_ramp_deg": 48.0,    # pinch ear underside ramps at 48 deg (> 45 deg -> 0 supports!)
    "bolt_z": 35.5,          # 1 x M3 x 16 + captive DIN 934 hex nut (9 mm meat below & above)
}
TUBE_CLEVIS_TOTAL_H = TUBE_CLEVIS["seat_z"] + TUBE_CLEVIS["engage"]   # 45.0 mm
TUBE_CLEVIS_PIN_TO_SEAT = TUBE_CLEVIS["seat_z"] - TUBE_CLEVIS["pin_z"]  # 11.5 mm

# ------------------------------------------------------------------------------------------
# Part 6: Universal mid-pillar diagonal X-brace / rail clip (cage_diag_brace_clip)
DIAG_CLIP = {
    "height": 22.0,          # compact pass-through Ø14.20 mm split pinch collar
    "bolt_z": 11.0,          # 1 x M3 x 16 + captive DIN 934 hex nut on +X ears
    "lug_pin_x": -17.0,      # M3 clevis lug on -X side (mates cage_tube_clevis, M3 rod, or paracord!)
    "lug_thick": 5.4,        # matches corner lug thickness
    "lug_cap_r": 5.5,
}

# ------------------------------------------------------------------------------------------
# Derived Diagonal & Tube-Budget Math (single source of truth for CAD, verifier & README)
def truss_geometry():
    """Compute exact pin-to-pin spans and CF strut cut lengths for side & rear diagonal braces."""
    pin_z_bot = BOTTOM_DECK_T + CORNER["lug_pin_z"]                  # 20.0 mm
    pin_z_top = Z_TOP_NODE_TOP - CORNER["lug_pin_z"]                 # 254.0 mm
    dz = pin_z_top - pin_z_bot                                       # 234.0 mm

    dx_side = 2.0 * (PILLAR_X - CORNER["lug_pin_offset"])            # 136.0 mm
    dy_end = 2.0 * (PILLAR_Y - CORNER["lug_pin_offset"])             # 80.0 mm

    side_pin_span = math.hypot(dx_side, dz)                          # 270.65 mm
    side_tube_len = side_pin_span - 2.0 * TUBE_CLEVIS_PIN_TO_SEAT    # 249.65 mm (exact 1/2 of 500 mm!)
    side_angle_deg = math.degrees(math.atan2(dz, dx_side))           # 59.83 deg

    end_pin_span = math.hypot(dy_end, dz)                            # 247.30 mm
    end_tube_len = end_pin_span - 2.0 * TUBE_CLEVIS_PIN_TO_SEAT      # 226.30 mm
    end_angle_deg = math.degrees(math.atan2(dz, dy_end))             # 71.13 deg

    # Horizontal rail lengths (if pinned horizontally between adjacent corner nodes or diag clips)
    horiz_side_tube = dx_side - 2.0 * TUBE_CLEVIS_PIN_TO_SEAT        # 115.0 mm
    horiz_end_tube = dy_end - 2.0 * TUBE_CLEVIS_PIN_TO_SEAT          # 59.0 mm

    # Mast heights with dual-point anchoring (cf_mast_base on bottom deck + top_deck integrated collar)
    mast_z0 = BOTTOM_DECK_T + CF_MAST_BASE_SEAT_Z                    # 14.0 mm above cage bottom
    mast_1_top = mast_z0 + TUBE_LEN                                  # 514.0 mm
    mast_2_top = mast_z0 + 2.0 * TUBE_LEN + CF_MAST_COUPLER_STOP_H   # 1018.0 mm
    mast_3_top = mast_z0 + 3.0 * TUBE_LEN + 2.0 * CF_MAST_COUPLER_STOP_H  # 1522.0 mm

    return {
        "cage_height_mm": Z_TOP_DECK_TOP,
        "arm_base_above_ground_mm": ARM_BASE_GROUND_HEIGHT_MM,
        "pin_z_bot_mm": pin_z_bot,
        "pin_z_top_mm": pin_z_top,
        "dz_mm": dz,
        "dx_side_mm": dx_side,
        "dy_end_mm": dy_end,
        "side_pin_span_mm": round(side_pin_span, 2),
        "side_diag_tube_len_mm": round(side_tube_len, 2),
        "side_diag_angle_deg": round(side_angle_deg, 2),
        "end_pin_span_mm": round(end_pin_span, 2),
        "end_diag_tube_len_mm": round(end_tube_len, 2),
        "end_diag_angle_deg": round(end_angle_deg, 2),
        "horiz_side_tube_len_mm": round(horiz_side_tube, 2),
        "horiz_end_tube_len_mm": round(horiz_end_tube, 2),
        "mast_dual_clamp_span_mm": round(Z_TOP_DECK_TOP - BOTTOM_DECK_T - TOP_DECK["mast_collar_h"], 1),
        "mast_1tube_top_above_cage_mm": round(mast_1_top, 1),
        "mast_2tube_top_above_cage_mm": round(mast_2_top, 1),
        "mast_2tube_top_above_ground_mm": round(BUGGY_DECK_HEIGHT_MM + mast_2_top, 1),
        "mast_3tube_top_above_cage_mm": round(mast_3_top, 1),
        "mast_3tube_top_above_ground_mm": round(BUGGY_DECK_HEIGHT_MM + mast_3_top, 1),
    }


def stability_summary():
    """Conservative static CoG and lateral tip-over math on Absima Hot Shot (255 mm outer width)."""
    # Effective tire contact-patch half-track: (255 mm outer - 38 mm tire width) / 2 = 108.5 mm
    half_track_m = 0.1085
    g = 9.81
    # Masses (kg) and heights above ground (m)
    m_buggy, z_buggy = 1.60, 0.065
    m_cage, z_cage = 0.60, 0.250
    m_mast, z_mast = 0.28, 0.680     # 2-tube mast + clamps + webcam
    m_arm_base, z_arm_base = 0.25, 0.415
    m_arm_reach, z_arm_reach = 0.50, 0.530  # moving links + Amazing Hand + FSR board
    reach_lat_m = 0.25               # worst-case lateral CoM outreach of moving links (tip at ~0.38 m)

    out = {}
    for label, m_ballast in (("unballasted", 0.0), ("ballast_1kg_low", 1.0)):
        z_bal = 0.115  # strapped right on cage_bottom_deck centerline
        M = m_buggy + m_cage + m_mast + m_arm_base + m_arm_reach + m_ballast
        z_cg = (
            m_buggy * z_buggy + m_cage * z_cage + m_mast * z_mast
            + m_arm_base * z_arm_base + m_arm_reach * z_arm_reach + m_ballast * z_bal
        ) / M
        # Stowed arm (lateral shift ~0.03 m)
        y_cg_stowed = (m_arm_reach * 0.03) / M
        tilt_stowed_deg = math.degrees(math.atan2(half_track_m - y_cg_stowed, z_cg))
        # Extended lateral pick
        y_cg_ext = (m_arm_reach * reach_lat_m) / M
        tilt_ext_deg = math.degrees(math.atan2(half_track_m - y_cg_ext, z_cg))
        tau_restore = (M - m_arm_reach) * g * half_track_m
        tau_overturn = m_arm_reach * g * (reach_lat_m - half_track_m)
        sf_tip = (M * g * half_track_m) / (m_arm_reach * g * reach_lat_m)
        out[label] = {
            "total_mass_kg": round(M, 2),
            "cg_height_mm": round(z_cg * 1000.0, 1),
            "stowed_tilt_deg": round(tilt_stowed_deg, 1),
            "extended_lat_cg_mm": round(y_cg_ext * 1000.0, 1),
            "extended_tilt_deg": round(tilt_ext_deg, 1),
            "static_tip_safety_factor": round(sf_tip, 2),
            "net_margin_Nm": round(tau_restore - tau_overturn, 2),
        }
    return out
