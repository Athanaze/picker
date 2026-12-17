// Picker Mission Control — Interactive 3D-Printed Parts & Assembly Guide
// 100% offline, lazy-mounted on demand, ground-truth mechanical specs from hardware/mechanical/.

const STORAGE_KEY = "picker.ui.assembly.checks";

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function imgUrl(file) {
  return `/ui/assembly/${file}`;
}

// ============================================================================
// GROUND-TRUTH ASSEMBLY DATA (extracted directly from hardware/mechanical/*)
// ============================================================================

const KITS = [
  {
    id: "cage",
    num: "1",
    shortTitle: "Buggy / Rover Cage",
    title: "3K Carbon-Fiber Elevated Rover Cage",
    subtitle:
      "Zero-support PETG space-frame cage for the Absima \"Hot Shot\" 1:10 4WD RC buggy elevating the LeRobot SO-101 arm (+ Amazing Hand) to ~373 mm above ground with dual-braced rear camera mast.",
    platesBadge: "K2 Plus Plates 4a + 4b (plus Plate 1 & 3 mast base)",
    specs: [
      { k: "Arm Base Elevation", v: "~373 mm", note: "273.0 mm cage + ~100 mm buggy deck (sim: 385 mm)" },
      { k: "CF Tube Stock", v: "6 × Ø14×12×500 mm", note: "3K roll-wrapped 1.0 mm wall · Ø14.20 mm split bores" },
      { k: "Mast Dual-Clamp Span", v: "229.0 mm", note: "cf_mast_base + top_deck integrated 38 mm collar" },
      { k: "SO-101 Mounting", v: "4-Way 0°/±90°/180°", note: "R=45.9 mm M4 arc-slots (6.2 mm wide) + C-clamp ledges" },
      { k: "Recommended Ballast", v: "1.0 kg Low Center", note: "CoG drops 251.7 → 219.4 mm · tip safety 2.80× → 3.67×" },
      { k: "PETG Mass (Config A)", v: "~574–647 g", note: "Plate 4a (457.5 g) + 4b (116.5 g) K2 Plus 20% gyroid" },
    ],
    gallery: [
      {
        file: "cage_assembly_hero.webp",
        title: "Full Assembled Rover Cage on Absima Hot Shot",
        desc: "SO-101 arm elevated to ~373 mm above ground, dual front/rear ESP32-CAM tabs on lower deck, and dual-braced 2-tube overhead camera mast.",
      },
      {
        file: "cage_exploded_detail.webp",
        title: "Exploded Corner Joint, Clevis & Inverted Top Deck",
        desc: "Compare cage_corner_foot (round flange holes, 46 mm) vs cage_corner_top (recessed M3 hex nut traps, 44 mm), axial cage_tube_clevis, and ribbed cage_top_deck.",
      },
      {
        file: "cage_detail_closeup.webp",
        title: "Truss Frame, Split Clamps & Coaxial Rear Mast",
        desc: "Four 250 mm vertical pillars, 248.7 mm side diagonals (59.5°), 224.3 mm rear diagonal (71.1°), 4-way SO-101 M4 arc-slots, and slotted 160 mm bottom deck.",
      },
      {
        file: "cage_print_layout.webp",
        title: "Zero-Support Print Orientation (All 20 Cage Parts)",
        desc: "Inverted cage_top_deck (smooth PEI face down), flat cage_bottom_deck, and all 18 corner nodes, clevises & brace clips (ZMin = 0.000 mm, Supports OFF).",
      },
    ],
    refTables: [
      {
        title: "6-Tube Carbon-Fiber Cut List (6 × 14×12×500 mm = 3,000 mm)",
        headers: ["Config", "Vertical Pillars", "Diagonal / Truss Bracing", "Uncut Mast Tubes", "Saw Cuts", "Arm / Mast Height"],
        rows: [
          {
            cls: "ag-row-recommended",
            cells: [
              "<strong>A. Recommended</strong><br><span class=\"pill pill-ok mono\">BEST OVERALL</span>",
              "<strong>2 tubes</strong> → 4 × <code>250.0 mm</code>",
              "<strong>1 tube</strong> → 2 × <code>248.7 mm</code> L/R sides (59.5°)<br><strong>1 tube</strong> → 1 × <code>224.3 mm</code> rear (71.1°) + 275 mm spare",
              "<strong>2 tubes</strong> (1,018 mm above cage)",
              "<strong>4</strong>",
              "Arm: <strong>~373 mm</strong><br>Mast top: <strong>~1,118 mm</strong> (set cam 915 mm)",
            ],
          },
          {
            cls: "",
            cells: [
              "<strong>B. Tall 3-Tube Mast</strong>",
              "<strong>2 tubes</strong> → 4 × <code>250.0 mm</code>",
              "<strong>1 tube</strong> → 2 × <code>248.7 mm</code> L/R sides + paracord/M3-rod rear X-tie",
              "<strong>3 tubes</strong> (1,522 mm above cage)",
              "<strong>3</strong> (zero waste)",
              "Arm: <strong>~373 mm</strong><br>Mast top: <strong>~1,622 mm</strong>",
            ],
          },
          {
            cls: "ag-row-warn",
            cells: [
              "<strong>C. Zero-Cut</strong><br><span class=\"pill pill-warn mono\">BENCH / SLOW ONLY</span>",
              "<strong>4 tubes</strong> → 4 × <code>500.0 mm</code> uncut",
              "Paracord / M3-rod X-braces via <code>cage_diag_brace_clip</code>",
              "<strong>2 tubes</strong> (1,018 mm above cage)",
              "<strong>0</strong>",
              "Arm: ~623 mm (high CoG! Needs ≥1.5 kg low ballast)",
            ],
          },
        ],
      },
      {
        title: "Fasteners & Hardware BOM (Config A — Full 3-Diagonal Cage)",
        headers: ["Qty", "Fastener / Hardware", "Where Used", "Fit Notes"],
        rows: [
          {
            cells: [
              "<strong>52–54</strong>",
              "<code>M3 × 16 mm</code> SHCS (ISO 4762)",
              "16× corner clamps, 24× corner flanges, 2× top-deck mast collar, 12× on 6 clevises (+2–4× brace clips)",
              "M3 × 14 mm also fits clamps; M3 × 16 gives ~2 mm margin everywhere",
            ],
          },
          {
            cells: [
              "<strong>52–54</strong>",
              "<code>M3 hex nut</code> (DIN 934, 5.5 mm AF)",
              "Captive pockets in all pinch ears, cage_corner_top flanges, clevis forks & under bottom deck",
              "Press squarely into recessed 5.75 mm AF hex traps before assembly",
            ],
          },
          {
            cells: [
              "<strong>4</strong>",
              "<code>M4 × 30 mm</code> SHCS + 4× M4 nut + 8× washers (Ø9–12 mm)",
              "SO-101 base_so101_v2 → cage_top_deck 4-way arc-slots",
              "Bolts cleanly in 0°, +90°, -90°, or 180° (or use SO-101 table C-clamps)",
            ],
          },
          {
            cells: [
              "<strong>4</strong>",
              "<code>M4 × 16 mm</code> bolts + 4× M4 nuts",
              "cf_mast_base → cage_bottom_deck rear 44 × 44 mm square",
              "Coaxial at X = -68 mm, Y = 0 with top-deck mast pinch collar",
            ],
          },
          {
            cells: [
              "<strong>4</strong>",
              "<code>M4</code> (or M3 + washer) bolts & standoffs",
              "cage_bottom_deck 8 universal chassis slots → Absima Hot Shot deck/posts",
              "160 mm deck width clears front tires at full steering lock",
            ],
          },
          {
            cells: [
              "<strong>2</strong>",
              "<code>20 mm</code> Velcro battery straps",
              "cage_bottom_deck central 22 × 4.5 mm strap slots",
              "Straps 1.0 kg LiPo / power bank / steel ballast low on centerline",
            ],
          },
        ],
      },
    ],
    steps: [
      {
        id: "cage-1",
        title: "Check Carbon Tube Fit with Fit Gauge First",
        figure: "mast_parts_closeup.webp",
        text: "Slide your real Ø14 × 12 mm 3K carbon-fiber tubes through the four labeled OD bores (+05, +15, +25, +35) on cf_mast_fit_gauge before starting assembly. All cage collars use a nominal +0.20 mm slip fit (Ø14.20 mm bore).",
        parts: ["1× cf_mast_fit_gauge (Plate 1)"],
        hardware: ["Ø14×12×500 mm 3K CF tubes"],
        watchout:
          "Ideal fit is a smooth slide with light slip — NEVER hammer a tight carbon tube into a PETG collar. If your batch runs oversized, lightly wet-sand tube ends with 400-grit or tune CLAMP_BORE_CLEARANCE in rover_cage/src/params.py.",
      },
      {
        id: "cage-2",
        title: "Cut Carbon-Fiber Tubes & Degrease All Ends with IPA",
        figure: "cage_detail_closeup.webp",
        text: "Cut your 6 × 500 mm stock tubes for Config A: cut 2 tubes in half for 4 × 250.0 mm vertical pillars, 1 tube in half for 2 × 248.7 mm left/right side diagonals (a ~1.0–1.3 mm hacksaw/Dremel kerf down the middle of a 500 mm tube yields exact ~248.7–249.5 mm halves!), and 1 tube to 224.3 mm for the rear diagonal. Keep 2 full 500 mm tubes UNCUT for the overhead camera mast.",
        parts: [],
        hardware: [
          "4 × 250.0 mm CF legs",
          "2 × 248.7 mm CF side diagonals",
          "1 × 224.3 mm CF rear diagonal",
          "2 × 500 mm uncut mast tubes",
          "Masking tape + 400-grit + IPA",
        ],
        watchout:
          "CARBON DUST SAFETY: Wrap masking tape tightly around each cut line, cut wet or outdoors with vacuum + N95 mask (never inhale carbon dust), deburr ends lightly, and wipe EVERY tube end with isopropyl alcohol to strip glossy mold-release wax so clamps grip without slipping.",
        danger: true,
      },
      {
        id: "cage-3",
        title: "Sort Corner Feet vs Corner Tops & Pre-Seat Captive M3 Hex Nuts",
        figure: "cage_exploded_detail.webp",
        text: "Separate your 8 orange corner blocks before installing nuts: 4× cage_corner_foot (46.0 mm tall, 3 ROUND through-holes in square flange) vs 4× cage_corner_top (44.0 mm tall, 3 HEXAGONAL nut pockets in square flange). Press DIN 934 M3 hex nuts squarely into ALL split-ear pockets (4 feet, 4 tops, 6 tube clevises, and the top-deck rear mast collar) AND into the 3 recessed flange hex traps on every cage_corner_top. Start all M3 × 16 pinch screws loosely (2–3 turns) without closing the 2.2 mm split gaps yet.",
        parts: [
          "4× cage_corner_foot (Plate 4a)",
          "4× cage_corner_top (Plate 4a)",
          "6× cage_tube_clevis (Plate 4a)",
          "1× cage_top_deck (Plate 4a)",
        ],
        hardware: ["52–54× DIN 934 M3 hex nuts", "M3 × 16 mm SHCS (start loosely)"],
        watchout:
          "LOOK-ALIKE TRAP: Corner Feet and Corner Tops look nearly identical at a glance! Check the 3 square-flange holes: HEX pockets = cage_corner_top (goes on top under cage_top_deck); ROUND through-holes = cage_corner_foot (bolts to cage_bottom_deck).",
      },
      {
        id: "cage-4",
        title: "Build the Lower Deck Sub-Assembly (Bottom Deck + Mast Base + 4 Feet)",
        figure: "cage_detail_closeup.webp",
        text: "Place cage_bottom_deck (224 × 160 × 6 mm flat plate) on the bench. Bolt cf_mast_base onto the rear 44 × 44 mm M4 square (X = -68 mm, Y = 0) with 4× M4 × 16 bolts + M4 nuts. Then bolt all 4× cage_corner_foot onto the four corners (X = ±87 mm, Y = ±58 mm) using 12× M3 × 16 screws + 12× M3 nuts underneath.",
        parts: [
          "1× cage_bottom_deck (Plate 4b)",
          "1× cf_mast_base (Plate 3)",
          "4× cage_corner_foot (Plate 4a)",
        ],
        hardware: ["4× M4 × 16 + M4 nuts", "12× M3 × 16 + M3 nuts"],
        watchout:
          "ORIENTATION CHECK: (1) Mount cf_mast_base with its split pinch ears facing FORWARD (+X toward center of deck) and its 3 heavy gussets facing REAR (-X). (2) Every cage_corner_foot is +45° symmetric (same part rotated 0/90/180/270°): orient each foot so its split pinch ears point OUTWARD at 45° away from the cage corner and its 2 orthogonal clevis lugs point INWARD along the cage edges!",
      },
      {
        id: "cage-5",
        title: "Seat the 4 Vertical Pillars, Optional Mid-Clips & 3 Diagonal CF Struts",
        figure: "cage_exploded_detail.webp",
        text: "Insert all 4 × 250.0 mm vertical carbon legs fully to the bottom seat of each cage_corner_foot (40 mm socket depth) and lightly snug the foot clamp screws. Slide any optional cage_diag_brace_clip collars onto the vertical pillars NOW before capping the top. Slide 6× cage_tube_clevis clamps (28 mm socket depth) onto both ends of the 2 × 248.7 mm side diagonals and 1 × 224.3 mm rear diagonal, pin the lower clevis forks onto the cage_corner_foot inward lugs (M3 × 16 + nut), slip the 4× cage_corner_top nodes onto the vertical pillars (38 mm deep), and pin the upper clevises to the cage_corner_top inward lugs.",
        parts: [
          "4× cage_corner_top (Plate 4a)",
          "6× cage_tube_clevis (Plate 4a)",
          "0–4× cage_diag_brace_clip (optional, Plate 4a)",
        ],
        hardware: [
          "4 × 250.0 mm vertical CF tubes",
          "2 × 248.7 mm side + 1 × 224.3 mm rear CF struts",
          "12× M3 × 16 + nuts (clevis clamps & pins)",
        ],
        watchout:
          "ORIENTATION CHECK: On each cage_corner_top, the flat flange with its 3 pre-seated captive M3 hex traps MUST face UP against cage_top_deck, with the 2 clevis lugs pointing INWARD matching the corner foot directly below! Make sure the rear diagonal clears the coaxial mast axis (the CAD geometry routes the rear diagonal cleanly between RL and RR behind/clear of cf_mast_base).",
      },
      {
        id: "cage-6",
        title: "Bolt Down cage_top_deck & Tighten All Clamps on a Flat Surface",
        figure: "cage_detail_closeup.webp",
        text: "Lower cage_top_deck smoothly onto the 4× cage_corner_top flanges with its SMOOTH PEI SO-101 FACE UP and its 11 mm torsion ribs + integrated 38 mm rear mast collar pointing DOWN. Confirm the top-deck rear mast collar lines up coaxially above cf_mast_base (X = -68 mm, Y = 0). Drive 12× M3 × 16 screws straight down from above into the 12 captive M3 hex nuts inside the 4 corner tops. Rest the assembled cage on a flat table so all 4 corners sit dead-square with zero twist, then tighten all vertical and diagonal split-clamp M3 screws alternating evenly.",
        parts: ["1× cage_top_deck (Plate 4a)"],
        hardware: ["12× M3 × 16 mm SHCS (top deck → corner tops)", "2.5 mm hex key"],
        watchout:
          "DO NOT OVER-CRUSH SPLIT CLAMPS: Stop tightening as soon as each carbon tube cannot twist by hand — NEVER crank an M3 pinch screw until the 2.2 mm split gap closes completely!",
      },
      {
        id: "cage-7",
        title: "Install Dual-Braced Camera Mast, SO-101 Arm, Ballast & Buggy Mount",
        figure: "cage_assembly_hero.webp",
        text: "Slide uncut Mast Tube 1 straight down through cage_top_deck's integrated 38 mm rear pinch collar and 50 mm deep into cf_mast_base (229 mm dual-clamp span cuts tip sway ~4×!). Snug both bottom and top-deck mast pinch screws evenly, join Mast Tube 2 with cf_mast_coupler, and clamp the camera head at ~815 mm above bottom deck (~915 mm above ground). Bolt the SO-101 arm base onto cage_top_deck's 4-way M4 arc-slots (4× M4 × 30 + 8× washers + 4× nuts) facing 0° forward or ±90° sideways toward the berry row, drop cables through the rear 26 × 11 mm pass-through slot, strap ~1.0 kg low ballast (LiPo/power bank) through the central Velcro slots on cage_bottom_deck, mount optional front/rear ESP32-CAMs at X = ±105 mm, and bolt cage_bottom_deck onto the Absima Hot Shot chassis standoffs via its 8 universal M4 slots.",
        parts: [
          "1× cf_mast_coupler + camera head + clips (Plate 3)",
        ],
        hardware: [
          "2 × 500 mm uncut CF mast tubes",
          "4× M4 × 30 + 8× washers + 4× M4 nuts (SO-101)",
          "4× M4 chassis bolts/standoffs",
          "2× 20 mm Velcro straps + ~1.0 kg low ballast",
        ],
        watchout:
          "BUGGY STABILITY & SUSPENSION: Strapping 1.0 kg low on cage_bottom_deck lowers CoG to 219.4 mm and raises extended-arm tip safety from 2.80× to 3.67× (19.8° tilt). With ~4.2 kg total mass on stock 1:10 coil shocks, add clip-on shock preload spacers to prevent body roll during arm swings.",
      },
    ],
  },

  {
    id: "mast",
    num: "2",
    shortTitle: "Camera Mast",
    title: "Modular 3K Carbon-Fiber Overhead Camera Mast",
    subtitle:
      "Vibration-free 1-, 2-, or 3-tube overhead pole-camera mast using uncut Ø14 × 12 × 500 mm 3K carbon tubes, matching the simulator's exact 48.43° downward pitch and 535 / 915–935 mm camera heights.",
    platesBadge: "K2 Plus Plate 3 (10 pcs, 136.3 g) + Plate 1 (Fit Gauge)",
    specs: [
      { k: "Tube Stock", v: "1–3 × 500 mm Uncut", note: "Zero tube cutting required! Ø14.0 OD × Ø12.0 ID" },
      { k: "Sim Camera Pitch", v: "48.43° Down", note: "Rigid head verified at 48.42° (0.01° error)" },
      { k: "Adjustable Clevis", v: "0° – 60° Tilt", note: "Dual-M3 arc lock w/ 48.4° index tick (for PIXY 2K)" },
      { k: "Camera Mounts", v: "1/4\"-20 + 27 mm M2", note: "Fits EMEET C960, PIXY 2K & 32×32 mm UVC modules" },
      { k: "Coupler Grip", v: "40 mm / Side", note: "84 mm tall · 4 mm central stop · 45° V-chevron notch" },
      { k: "Base Pattern", v: "44 × 44 mm M4", note: "4-corner rover/bench square + 2× centerline 2020 holes" },
    ],
    gallery: [
      {
        file: "mast_assembly_hero.webp",
        title: "1-Tube Deck Mast (~535 mm) vs 2-Tube Coupled Mast (1,012 mm)",
        desc: "Pass-through camera clamp slides continuously along the upper tube so you hit exact 535 mm deck or 915–935 mm ground heights with zero tube cuts.",
      },
      {
        file: "mast_exploded_coupler.webp",
        title: "Exploded Inline Dual-Pinch Coupler & Optional Cross-Ply Spigot",
        desc: "40 mm grip per tube around a 4 mm central stop, 45° V-chevron decoupling notch for independent clamping, 4× M3 × 16 + captive nuts, and horizontal-ply internal spigot.",
      },
      {
        file: "mast_camera_heads.webp",
        title: "Rigid 48.4° Head vs Adjustable 0°–60° Dual-M3 Tilt Clevis",
        desc: "Left: single-piece zero-droop 48.4° simulator head (29 mm open thumbscrew bay). Right: 0°–60° tilt clevis with 14 mm-radius arc lock and engraved 48.4° alignment tick.",
      },
      {
        file: "mast_parts_closeup.webp",
        title: "Core Printed Mast Parts Lineup",
        desc: "Gusseted cf_mast_base, V-notched cf_mast_coupler, rigid 48.4° camera head, labeled OD/ID cf_mast_fit_gauge, horizontal cf_mast_spigot, and snap-on USB cable clip.",
      },
      {
        file: "mast_print_layout.webp",
        title: "Zero-Support Print Orientation (All 8 Mast Parts)",
        desc: "All 8 mast parts laid out at ZMin = 0.000 mm with Supports OFF (4 walls, 25% gyroid PETG; fits Plate 3 on K2 Plus in 4h 19m).",
      },
    ],
    refTables: [
      {
        title: "Modular Tube Stack Heights (Zero Tube Cutting Required)",
        headers: ["Configuration", "500 mm Tubes", "Couplers", "Tube Top", "Upper Clamp Zone", "Camera Lens Range", "Best Use Case"],
        rows: [
          {
            cells: [
              "<strong>1-Tube Deck / Bench</strong>",
              "1",
              "0",
              "508 mm",
              "58 – 508 mm",
              "<strong>510 – 540 mm</strong>",
              "Direct on rover deck or bench beside SO-101 (hits 535.5 mm sim height)",
            ],
          },
          {
            cls: "ag-row-recommended",
            cells: [
              "<strong>2-Tube Coupled</strong><br><span class=\"pill pill-ok mono\">RECOMMENDED</span>",
              "2",
              "1",
              "1,012 mm",
              "552 – 1,012 mm",
              "<strong>590 – 1,040 mm</strong>",
              "Rover cage dual-braced mast or floor rig (hits exact 915 / 935–1,015 mm)",
            ],
          },
          {
            cells: [
              "<strong>3-Tube Floor-by-Desk</strong>",
              "3",
              "2",
              "1,516 mm",
              "1,056 – 1,516 mm",
              "<strong>1,090 – 1,545 mm</strong>",
              "Floor standing beside a 750 mm workbench (hits 750 + 535 = 1,285 mm)",
            ],
          },
        ],
      },
      {
        title: "Fasteners & Hardware BOM (One 2-Tube Mast)",
        headers: ["Qty", "Fastener / Hardware", "Where Used", "Notes"],
        rows: [
          {
            cells: [
              "<strong>8</strong>",
              "<code>M3 × 16 mm</code> SHCS + 8× DIN 934 M3 hex nut",
              "2× base + 4× coupler + 2× camera head",
              "Add +4× per extra coupler; M3 × 14 mm sits flush",
            ],
          },
          {
            cells: [
              "<strong>2</strong>",
              "<code>M3 × 25 mm</code> SHCS + 2× M3 hex/nyloc nut",
              "Adjustable 0°–60° tilt clevis pivot & arc-lock slot (optional)",
              "23 mm ear-to-ear span; optional M3 washers",
            ],
          },
          {
            cells: [
              "<strong>1</strong>",
              "<code>1/4\"-20 UNC</code> thumbscrew (10–14 mm shank)",
              "Camera head slot → EMEET C960 / PIXY 2K",
              "Or 4× M2 × 6 mm self-tapping screws for a 32×32 mm UVC module",
            ],
          },
          {
            cells: [
              "<strong>2–4</strong>",
              "<code>M4</code> (or M3 + washer) bolts / wood screws",
              "cf_mast_base flange (Ø4.4 mm holes)",
              "4× corners (44×44 mm) on rover/bench, or 2× Y-centerline on 2020 extrusion",
            ],
          },
        ],
      },
    ],
    steps: [
      {
        id: "mast-1",
        title: "Test Real Carbon Tubes with cf_mast_fit_gauge",
        figure: "mast_parts_closeup.webp",
        text: "Slide your Ø14 × 12 mm 3K carbon tubes through the +05, +15, +25, +35 OD bores and test the two hollow ID pegs (-35 = Ø11.65 mm, -20 = Ø11.80 mm) inside the tube bore if you plan to install the optional internal spigot.",
        parts: ["1× cf_mast_fit_gauge (Plate 1)"],
        hardware: ["Ø14×12×500 mm 3K CF tubes"],
        watchout:
          "Nominal clamp bore is +0.20 mm (Ø14.20 mm) and spigot OD is 11.65 mm (-0.35 mm). Pre-clamp fit should slide smoothly by hand — the 2.2 mm split gap closes cleanly by 0.2–0.6 mm when bolted.",
      },
      {
        id: "mast-2",
        title: "Seat Captive M3 Hex Nuts in Base, Coupler & Camera Head",
        figure: "mast_exploded_coupler.webp",
        text: "Press DIN 934 M3 hex nuts firmly into the recessed 5.75 mm AF hex pockets on cf_mast_base (2×), cf_mast_coupler (4×), and your chosen camera head (2×). Thread M3 × 16 screws loosely (2–3 turns) so the split bores stay open for easy tube insertion.",
        parts: [
          "1× cf_mast_base (Plate 3)",
          "1× cf_mast_coupler (Plate 3)",
          "1× cf_mast_camera_head OR tilt clamp (Plate 3)",
        ],
        hardware: ["8× DIN 934 M3 hex nuts", "8× M3 × 16 mm SHCS"],
        watchout:
          "Never use bare set screws on 1.0 mm-wall carbon tubes — always clamp via these full-circumference split collars so clamping load spreads across ~1,700 mm² of tube wall.",
      },
      {
        id: "mast-3",
        title: "Bolt Down cf_mast_base (Rover Bottom Deck, 2020 Extrusion, or Bench)",
        figure: "mast_parts_closeup.webp",
        text: "Bolt cf_mast_base (62 × 62 mm flange) using 4× M4 bolts on the 44 × 44 mm corner square (rover cage_bottom_deck or plywood bench plate clamped with a C-clamp) OR 2× M4 T-nut bolts along the Y-centerline 44 mm holes onto 2020 aluminum extrusion.",
        parts: ["1× cf_mast_base (Plate 3)"],
        hardware: ["2–4× M4 bolts / wood screws / 2020 T-nuts"],
        watchout:
          "ORIENTATION: The 3 heavy buttress gussets sit on the solid back side (120°/180°/240°); the split pinch ears face forward (+X). On the rover cage, orient the pinch ears forward toward the center of cage_bottom_deck.",
      },
      {
        id: "mast-4",
        title: "Degrease Tube Ends & Seat Mast Tube 1 in Base",
        figure: "mast_assembly_hero.webp",
        text: "Wipe both ends of each carbon tube with isopropyl alcohol (removes glossy mold-release wax). Insert Tube 1 straight into cf_mast_base all the way to the internal floor (50.0 mm socket depth, bottoms at Z = 8.0 mm above base bottom). Tighten the two base M3 screws alternating evenly until Tube 1 cannot twist by hand.",
        parts: ["1× cf_mast_base"],
        hardware: ["1× 500 mm CF Tube 1", "Isopropyl alcohol wipe", "2.5 mm hex key"],
        watchout:
          "If installing inside the Rover Cage, slide Tube 1 straight down THROUGH cage_top_deck's integrated rear mast collar into cf_mast_base before tightening either clamp!",
      },
      {
        id: "mast-5",
        title: "Couple Tube 2 (and Optional Internal Cross-Ply Spigot)",
        figure: "mast_exploded_coupler.webp",
        text: "Slide cf_mast_coupler 40.0 mm onto the top of Tube 1 until it seats cleanly on the internal 4.0 mm stop lip. Optionally drop cf_mast_spigot (Ø11.65 × 64 mm, 30 mm per side) halfway into Tube 1 for cross-ply axial bending stiffness — OR omit the spigot to keep the Ø12.0 mm central pass-through open for internal wires. Seat Tube 2 40.0 mm deep into the upper socket and tighten all four coupler M3 screws alternating evenly.",
        parts: ["1× cf_mast_coupler (Plate 3)", "0–1× cf_mast_spigot (optional, Plate 3)"],
        hardware: ["1× 500 mm CF Tube 2", "4× M3 × 16 + captive nuts (already started)"],
        watchout:
          "COUPLER EXCLUSION ZONE: On a 2-tube mast, the coupler occupies Z = 468–552 mm (second coupler on 3-tube mast: Z = 972–1,056 mm). Leave ≥5 mm clearance between the coupler and any cable clip or camera clamp. Notice the 45° V-chevron notch decouples lower & upper ears so slightly different tube ODs clamp independently.",
      },
      {
        id: "mast-6",
        title: "Slide On Camera Head, Attach Webcam & Route USB Cable",
        figure: "mast_camera_heads.webp",
        text: "Slide either the rigid 48.4° cf_mast_camera_head (best for fixed EMEET C960 / 32×32 UVC) OR the pre-assembled adjustable tilt clevis (cf_mast_camera_tilt_clamp + cf_mast_camera_tilt_plate joined with 2× M3 × 25 pivot + below-pivot arc-lock bolts — best for upright 0° PIXY 2K gimbal or tunable 0°–60° pitch, with engraved 48.4° index tick) down onto the top tube to target height (~535 mm on 1-tube deck mast; 915–935 mm above ground on 2-tube mast). Attach camera via 1/4\"-20 thumbscrew from underneath (or 4× M2 × 6 self-tapping into the 27 mm square) and snap 3–4× cf_mast_cable_clip along the mast.",
        parts: [
          "1× cf_mast_camera_head OR tilt clamp + tilt plate (Plate 3)",
          "3–4× cf_mast_cable_clip (Plate 3)",
        ],
        hardware: [
          "1× 1/4\"-20 thumbscrew (or 4× M2 × 6)",
          "2× M3 × 25 + nuts (tilt clevis only)",
          "Webcam USB cable",
        ],
        watchout:
          "Leave a gentle slack loop of USB cable behind the camera head (and optionally loop a 2.5 mm zip tie through the head's rear 3.2 × 2.0 mm tie slot) so cable tug never twists the camera aim.",
      },
    ],
  },

  {
    id: "saddle",
    num: "3",
    shortTitle: "Hand Saddle & Wrist Cam",
    title: "Amazing Hand Dorsal Saddle & Hand-Eye Camera Brackets",
    subtitle:
      "Bolt-on PETG dorsal saddle for the 28.0 × 34.0 mm STM32G431CBT6 Rev-B2 sensor PCB (zero glue, zero new holes) plus 25° approach & 45° close-grasp 32 × 32 mm hand-eye camera brackets.",
    platesBadge: "K2 Plus Plate 2a (Original 17.2 mm) OR Plate 2b (Enhanced 22.2 mm)",
    specs: [
      { k: "Pick Saddle Variant", v: "17.2 vs 22.2 mm", note: "Measure wrist interface depth: Orig=17.2 · Enh=22.2 mm" },
      { k: "Target PCB", v: "28.0 × 34.0 mm", note: "STM32G431 Rev-B2 · 18×26 mm M2 inserts (H1–H3)" },
      { k: "MK1 Mic & SW1 BOOT", v: "100% Unobstructed", note: "60° open MK1 cone · Ø10 mm SW1 DFU access column" },
      { k: "Camera Brackets", v: "25° & 45° (32 mm)", note: "2.72 mm (25°) & 3.00 mm (45° K1-trim) clear of PCB" },
      { k: "Shell Screws", v: "4× 2.5 × 22 mm", note: "Replaces Pollen 2.5 × 8 (20 mm fits; 25 mm bottoms!)" },
      { k: "PCB Screws", v: "3× M2 × 4 mm ONLY", note: "2.4 mm thread in insert (M2 × 5 mm bottoms out!)" },
    ],
    gallery: [
      {
        file: "saddle_hero.webp",
        title: "Assembled Dorsal Saddle + STM32G431 PCB + 25° Wrist Cam",
        desc: "Amazing Hand (Right) on SO-101 wrist showing orange PETG saddle, 28 × 34 mm Rev-B2 PCB, color-coded J1–J4 FSR cables, rear USB-C relief, and 25° camera bracket.",
      },
      {
        file: "saddle_exploded.webp",
        title: "Exploded Fastener Stack (Inserts, Shell Screws, PCB & Cam)",
        desc: "Shows 5 brass heat-set inserts (3× M2 + 2× M3), 4× 2.5 × 22 mm shell screws, 3× M2 × 4 mm PCB screws, 2× M3 × 8 mm bracket screws, and 4× M2 × 6 camera screws.",
      },
      {
        file: "saddle_closeup.webp",
        title: "Dorsal PCB Close-Up (MK1 Mic, SW1 BOOT, J1–J4 & D2/D3 LEDs)",
        desc: "Verify J5 USB-C faces the wrist, J1/J2 face the left (thumb) side, MK1 top-port mic sits unobstructed between J1 & J2, and SW1 BOOT button stays wide open.",
      },
      {
        file: "saddle_underside_cutaway.webp",
        title: "Conformal Underside Pegs & Rev-B2 Clearance Cutaway",
        desc: "Left: 4× Ø4.8 mm locator pegs, pocketed ribs, and the two 0.8 mm-deep USB-C shell-leg reliefs. Right: cyan MK1 60° acoustic cone & amber SW1 BOOT access column.",
      },
      {
        file: "saddle_print_layout.webp",
        title: "Zero-Support Print Orientation (Saddle + 25° & 45° Brackets)",
        desc: "Seat-face down saddle with upright 60 mm thumb-cable U-channel arm alongside both 25° (taller/steeper) and 45° (flatter/longer) camera brackets.",
      },
    ],
    refTables: [
      {
        title: "Verified FSR Cable Cut Lengths (JST GH 1.25 mm Connector Face → Fingertip Joint)",
        headers: ["Jack / Finger", "Cut Length", "Saddle Exit & Anchor Path", "Slack Allowance Included"],
        rows: [
          { cells: ["<strong>J1 · F1 Thumb</strong>", "<code>280 mm</code>", "Left-rear groove → down left 60 mm U-channel thumb arm (2 arm ties)", "Open route + 41.3 mm flex + 15 mm margin"] },
          { cells: ["<strong>J2 · F2 Index</strong>", "<code>205 mm</code>", "Left-front groove → ties F2a & F2b → Index dorsum", "Includes ≥22 mm MCP + ≥20 mm PIP flat-fold loops"] },
          { cells: ["<strong>J3 · F3 Middle</strong>", "<code>210 mm</code>", "Right-front groove → ties F3a & F3b → Middle dorsum", "Includes ≥22 mm MCP + ≥20 mm PIP flat-fold loops"] },
          { cells: ["<strong>J4 · F4 Ring</strong>", "<code>205 mm</code>", "Right-rear groove → shared tie F4 (with cam cable) → Ring dorsum", "Includes ≥22 mm MCP + ≥20 mm PIP flat-fold loops"] },
        ],
      },
      {
        title: "Fasteners, Heat-Set Inserts & Cable BOM (One Hand)",
        headers: ["Qty", "Part", "Location", "Critical Limits"],
        rows: [
          { cells: ["<strong>4</strong>", "<code>2.5 × 22 mm</code> pan-head plastic screw (or M2.5 × 22)", "Saddle → hand top-shell wells S1–S4", "Head Ø≤5.0 mm; 2.5 × 20 fits; <strong>25 mm bottoms out!</strong>"] },
          { cells: ["<strong>3</strong>", "<code>M2</code> brass heat-set insert (L≤3.2, OD 3.5–3.6 mm)", "PCB seat H1–H3 (Ø3.2 × 3.2 mm holes)", "Melt flush with Z = 35.0 mm top face at ~230 °C"] },
          { cells: ["<strong>3</strong>", "<code>M2 × 4 mm</code> screw (head Ø≤4.0 mm)", "STM32G431 Rev-B2 PCB → H1–H3", "<strong>M2 × 4 ONLY!</strong> M2 × 5 bottoms out"] },
          { cells: ["<strong>2</strong>", "<code>M3</code> brass heat-set insert (L≤4.5, OD 4.2–4.6 mm)", "Camera pad C1, C2 (Ø4.0 × 4.5 mm holes)", "Melt flush with flat top pad"] },
          { cells: ["<strong>2</strong>", "<code>M3 × 8 mm</code> SHCS (ISO 4762)", "25° or 45° camera bracket → C1, C2", "Install <strong>C2 (front) FIRST</strong> before camera module"] },
          { cells: ["<strong>4</strong>", "<code>M2 × 6 mm</code> self-tapping (Feetech servo screws)", "32 × 32 mm UVC cam → bracket (27 mm square)", "Ø1.8 mm self-tapping pilot holes"] },
          { cells: ["<strong>~16 + 1</strong>", "<code>2.5×100 mm</code> ties + 1× <code>3.6×150 mm</code> tie", "7 saddle + 2 thumb-arm + 1 bracket + fingers + rear USB", "3.6 mm tie (≤1.3 mm thick) bundles USB-C + cam USB"] },
          { cells: ["<strong>5 + 1</strong>", "Latching <code>JST GH 1.25</code> 2-pin 28 AWG (300 mm) + silicone USB-C", "J1–J4 (1 spare) + J5 host link", "Must be latching JST GH (NOT Molex PicoBlade!); USB-C overmold ≤12.5×8.9 mm"] },
        ],
      },
    ],
    steps: [
      {
        id: "saddle-1",
        title: "Verify Hand Variant (Original 17.2 mm vs Enhanced 22.2 mm) & Melt Inserts",
        figure: "saddle_underside_cutaway.webp",
        text: "Measure your Amazing Hand wrist interface depth along the arm axis: 17.2 mm = Original (use fsr_saddle_original from Plate 2a, 78.7 mm wide) vs 22.2 mm = Enhanced (use fsr_saddle_enhanced from Plate 2b, 79.2 mm wide — S3/S4 front pegs differ by up to 0.8 mm!). Heat-set the 3× M2 brass inserts (H1–H3, L≤3.2 mm) and 2× M3 brass inserts (C1, C2, L≤4.5 mm) straight down flush with the flat top face at ~230 °C for PETG.",
        parts: ["1× fsr_saddle_original (Plate 2a) OR fsr_saddle_enhanced (Plate 2b)"],
        hardware: ["3× M2 inserts (L≤3.2)", "2× M3 inserts (L≤4.5)", "Soldering iron @ ~230 °C"],
        watchout:
          "FLUSH SEAT CHECK: Verify zero melted plastic lip or brass rim stands proud above the flat Z = 35.0 mm PCB seat — scrape flat with a sharp blade if needed so the Rev-B2 PCB rests evenly without flexing.",
      },
      {
        id: "saddle-2",
        title: "Mount Dorsal Saddle onto Amazing Hand Top Shell (S1–S4)",
        figure: "saddle_exploded.webp",
        text: "Remove Pollen's four existing 2.5 × 8 mm top-shell screws while leaving the top shell seated on the hand. Drop the saddle's four Ø4.8 mm locator pegs straight into the Ø5.0 mm screw wells (S1–S4), verify zero rock, and drive 4× 2.5 × 22 mm screws gently through the counterbores into the existing Ø2.0 mm rigid-frame pilots.",
        parts: ["1× fsr_saddle_* (with inserts installed)"],
        hardware: ["4× 2.5 × 22 mm pan-head screws (2.5 × 20 OK)"],
        watchout:
          "NEVER USE 25 mm SCREWS (they bottom out inside the rigid hand frame!). Snug by hand only — do not strip the plastic pilots.",
        danger: true,
      },
      {
        id: "saddle-3",
        title: "Seat the 28.0 × 34.0 mm STM32G431 Rev-B2 PCB",
        figure: "saddle_closeup.webp",
        text: "Place the Rev-B2 sensor PCB flat onto the saddle seat with the J5 USB-C receptacle pointing REAR toward the wrist/arm and the J1/J2 (F1/F2) jacks on the LEFT (thumb) side. Confirm the J5 through-hole shell legs drop cleanly into the two 0.8 mm-deep USB_LEG_RELIEF pockets so the board lies dead flat, then fasten with 3× M2 × 4 mm screws at H1–H3.",
        parts: ["STM32G431CBT6 Rev-B2 PCB (28.0 × 34.0 mm)"],
        hardware: ["3× M2 × 4 mm screws (head Ø≤4.0 mm)"],
        watchout:
          "USE M2 × 4 mm ONLY: M2 × 5 mm screws bottom out inside the 3.2 mm M2 inserts and can crack the saddle boss or leave the PCB loose! Bottom TP1–TP6 test pads stay ≥6.67 mm isolated from every screw/insert.",
        danger: true,
      },
      {
        id: "saddle-4",
        title: "USB-DFU Bring-Up & LED / Mic Clearance Check",
        figure: "saddle_closeup.webp",
        text: "Before crowding the board with wires, test DFU bring-up: hold the tactile SW1 (BOOT) button straight down through its open Ø10 mm top access zone while plugging in a straight USB-C cable (enters ST AN2606 Pattern 15 ROM USB-DFU 0483:df11). Confirm both D2 (Green STAT) and D3 (Red FAULT) LEDs are clearly visible from above/behind, and verify the MK1 (ZTS6216) top-port MEMS mic between J1 and J2 is 100% open to air.",
        parts: [],
        hardware: ["Straight silicone-jacket USB-C cable (overmold ≤12.5×8.9 mm)"],
        watchout:
          "NEVER route any wire, tape, or zip tie across the MK1 (ZTS6216) top-port microphone hole between J1 and J2 — its 60° upward acoustic cone must stay completely unobstructed!",
      },
      {
        id: "saddle-5",
        title: "Plug & Route J1–J4 FSR Cables Through Saddle Grooves",
        figure: "saddle_hero.webp",
        text: "Click the four latching JST GH 1.25 mm plugs into J1 (Thumb, 280 mm), J2 (Index, 205 mm), J3 (Middle, 210 mm), and J4 (Ring, 205 mm), leaving 2–3 mm strain slack before the first tie. Press each 28 AWG twisted pair into its flush saddle groove and secure with 2.5 × 100 mm zip ties through the saddle tunnels (F1 runs down the left 60 mm U-channel thumb arm with 2 arm ties; F2 left-front F2a/F2b; F3 right-front F3a/F3b; F4 right-rear).",
        parts: [],
        hardware: ["4× JST GH 1.25 mm FSR cables", "~14× 2.5 × 100 mm zip ties"],
        watchout:
          "FINGER FLEX LOOPS: Leave flat-folded ≥22 mm MCP and ≥20 mm PIP slack loops dorsally on every finger, and confirm cables stay ≥1.75 mm clear of the four JST GH plug latch tabs so you can unplug sensors later.",
      },
      {
        id: "saddle-6",
        title: "Anchor Rear USB-C Cable with Wrist Service Loop",
        figure: "saddle_underside_cutaway.webp",
        text: "Seat the straight USB-C plug into J5 along the lowered rear channel (Z = 32.5 mm, anchor zone Z = 33.8 mm — clears overmolds up to 12.5 × 8.9 mm of any length) and secure it at the rear USB anchor using one 3.6 × 150 mm zip tie (≤1.3 mm thick). Leave a ~120 mm service loop across the SO-101 wrist-roll joint.",
        parts: [],
        hardware: ["1× 3.6 × 150 mm zip tie (≤1.3 mm thick)"],
        watchout:
          "Verify full 360° SO-101 wrist roll and -95°..+90° wrist flex never pull taut on the USB-C connector — all motion strain must terminate at the rear zip-tie anchor.",
      },
      {
        id: "saddle-7",
        title: "Mount Optional 25° or 45° Hand-Eye Camera Bracket",
        figure: "saddle_exploded.webp",
        text: "Choose 25° (wider approach view ahead of open fingers, 22.9 mm tall) or 45° (steeper close-grasp view keeping fingertips framed through half-closure, 19.7 mm tall, K1-trimmed 3.00 mm clear of Rev-B2 PCB). Bolt onto C1/C2 with 2× M3 × 8 mm SHCS: drive C2 (front) FIRST, then C1 through the rear leg notch. Fasten the 32 × 32 mm UVC module onto the 4 standoffs (27 mm square) with 4× M2 × 6 mm self-tapping screws, tie its USB cable to the bracket's right leg, and run it along the X = 48.2 mm right-flank groove (shared tie at F4 → CAM anchor → rear USB anchor).",
        parts: ["1× camera_bracket_32mm_25deg OR 45deg (Plate 2a/2b)"],
        hardware: ["2× M3 × 8 mm SHCS", "4× M2 × 6 mm self-tapping", "2× 2.5 mm zip ties"],
        watchout:
          "ASSEMBLY ORDER: Install front screw C2 into the bracket BEFORE bolting the 32 × 32 mm camera PCB onto the front standoffs, otherwise the camera module blocks screwdriver access to C2!",
      },
    ],
  },

  {
    id: "puck",
    num: "4",
    shortTitle: "FSR Fingertip Pucks",
    title: "Amazing Hand Fingertip FSR400B Sleeves & Actuator Pucks",
    subtitle:
      "Soft TPU 85A–95A slip-on fingertip caps (3× standard +X, 1× mirrored -X) + rigid PETG backing shims eliminate the bare ~20 g FSR dead-zone for 0.016 g berry-gentle touch resolution.",
    platesBadge: "TPU Batch (17.3 g Core) + Plate 1 (6× PETG Shims) + Plate 5 (Opt. Mold)",
    specs: [
      { k: "Resolution Gain", v: "~20 g → 0.016 g", note: "Mild ~26 g TPU preload unlocks Interlink GRAPH_RF (4× OSR)" },
      { k: "Concentric Boss", v: "Ø4.40 mm Flat", note: "0.340 mm radial margin inside Ø5.08 mm active circle" },
      { k: "Spacer Relief", v: "0.35–0.37 mm Air", note: "Zero load shunting onto Ø7.62 mm outer spacer ring" },
      { k: "Flex-Tail Radius", v: "R = 7.20 mm", note: "+80% above 4.0 mm min · 0.55 mm radial clearance" },
      { k: "Right Hand Qty", v: "3× Std + 1× Mirror", note: "4× PETG shims (print 6×) · Left Hand: 3× Mirror + 1× Std" },
      { k: "Hand Compatibility", v: "All 4 Fingers Equal", note: "Identical X-symmetric Distal_Shell on Original & Enhanced" },
    ],
    gallery: [
      {
        file: "puck_assembly_hero.webp",
        title: "Exploded Tactile Stack & Assembled Translucent TPU Sleeve",
        desc: "Left: Distal bone, Distal_Shell, contoured PETG backing shim, FSR400B Short Tail (R=7.20 mm bend), slip-on Part B TPU sleeve, and Part A standalone pucks. Right: open pin bay & 28°-gabled zip-tie anchor.",
      },
      {
        file: "puck_cross_section_and_print.webp",
        title: "Y = 81.0 mm Cross-Section Audit & Zero-Support Print Bed",
        desc: "Left: true cutaway proving Ø4.40 mm boss < Ø5.08 mm active circle < Ø7.62 mm outer spacer ring with 0.37 mm annular air relief. Right: Tip-down TPU sleeve, Part A puck, shim, and Part C 2-cavity silicone mold.",
      },
    ],
    refTables: [
      {
        title: "Right Amazing Hand 4-Finger Sleeve Assignment (Leaves Index–Middle Gap 100% Wire-Free!)",
        headers: ["Finger (Right Hand)", "Saddle Jack", "Sleeve File (TPU 85A–95A)", "Tail Exit Side", "Routing Benefit"],
        rows: [
          { cells: ["<strong>F1 · Thumb</strong>", "<code>J1</code> (left-rear)", "<code>fingertip_fsr_sleeve</code> (<strong>+X</strong>)", "Outer radial-dorsal", "Pin bay & zip-tie stay outside palm pinch cavity (7.1 mm closer to thumb arm)"] },
          { cls: "ag-row-recommended", cells: ["<strong>F2 · Index</strong>", "<code>J2</code> (left-front)", "<code>fingertip_fsr_sleeve_mirror</code> (<strong>-X</strong>)", "Outer radial LEFT", "Exits away from Middle straight to J2 — <strong>Index–Middle gap 100% clear!</strong>"] },
          { cells: ["<strong>F3 · Middle</strong>", "<code>J3</code> (right-front)", "<code>fingertip_fsr_sleeve</code> (<strong>+X</strong>)", "Right flank", "Aligns with J3; smooth blank wall faces Index"] },
          { cells: ["<strong>F4 · Ring</strong>", "<code>J4</code> (right-rear)", "<code>fingertip_fsr_sleeve</code> (<strong>+X</strong>)", "Outer ulnar RIGHT", "Exits on outer right flank to J4; smooth blank wall faces Middle"] },
        ],
      },
      {
        title: "Tactile Stack Hardware & Adhesive Spec (4 Fingers)",
        headers: ["Qty", "Item", "Key Spec / Placement", "Notes"],
        rows: [
          { cells: ["<strong>4</strong> (print 6)", "<code>fsr400b_backing_shim</code> (PETG)", "Ø8.4 × 1.3 mm (0.42 mm center, X-symmetric)", "Bridges 0.70 mm Distal_Shell curvature → dead-flat FSR seat"] },
          { cells: ["<strong>4</strong>", "Interlink <code>FSR400B Short Tail</code>", "Ø7.62 mm disc · Ø5.08 mm active · 0.30 mm thick", "NEVER seal the air vent at the end of the flex tail!"] },
          { cells: ["<strong>3 + 1</strong>", "TPU sleeves (<code>3× std + 1× mirror</code>)", "Shore 85A–95A TPU (17.3 g total for 4)", "Print +1 spare each (+8.7 g); Left Hand inverts to 3× mirror + 1× std"] },
          { cells: ["<strong>4</strong>", "Zero-heat <code>2.54 mm</code> female Dupont pigtails", "Crimp/join to 1 turn/cm twisted 28 AWG GH harness", "Insulate with plain non-adhesive heat-shrink"] },
          { cells: ["<strong>4</strong>", "<code>2.5 × 100 mm</code> zip ties + thin film tape", "Non-foam double-sided film tape ≤0.10 mm thick", "Or whisper-thin flexible silicone adhesive under shim"] },
        ],
      },
    ],
    steps: [
      {
        id: "puck-1",
        title: "Bond Contoured PETG Backing Shim onto Distal_Shell Palmar Pad",
        figure: "puck_cross_section_and_print.webp",
        text: "Wipe the Amazing Hand Distal_Shell palmar pad (~12 mm from fingertip apex, centered at Y = 81.0 mm) with isopropyl alcohol. Bond one PETG fsr400b_backing_shim (CURVED side against the rounded finger shell, DEAD-FLAT Ø8.4 mm face outward) using thin ≤0.10 mm non-foam double-sided film tape or a tiny drop of flexible silicone adhesive. Verify zero rock.",
        parts: ["4× fsr400b_backing_shim (Plate 1 — 6 printed incl. 2 spares)"],
        hardware: ["IPA wipe", "≤0.10 mm non-foam double-sided film tape"],
        watchout:
          "ORIENTATION: Each tiny Ø8.4 mm shim has one subtly curved underside (matching the ~11.9 mm Distal_Shell bow) and one dead-flat top. Place curved face against the finger so the FSR400B sits 100% flat!",
      },
      {
        id: "puck-2",
        title: "Mount Interlink FSR400B Short Tail & Curve Flex Tail Along Correct Side",
        figure: "puck_assembly_hero.webp",
        text: "Center the Ø7.62 mm FSR400B disc flat onto the Ø8.4 mm backing shim using ≤0.10 mm non-foam film tape with zero air bubbles or grit. Orient the 4.1 mm polyester flex tail laterally: +X (right) on F1 Thumb, F3 Middle, and F4 Ring; -X (left) on F2 Index (invert for Left Hand). Gently curve the tail around the finger flank at ~R = 7.2 mm.",
        parts: [],
        hardware: ["4× Interlink FSR400B Short Tail", "≤0.10 mm non-foam film tape"],
        watchout:
          "CRITICAL SENSOR RULE: NEVER cover or seal the tiny air-vent channel at the tail end of the FSR400B, and NEVER crease the polyester tail sharper than R = 4.0 mm (our channel enforces R = 7.20 mm).",
        danger: true,
      },
      {
        id: "puck-3",
        title: "Terminate the 2.54 mm Crimped Pins (Zero-Heat Method)",
        figure: "puck_assembly_hero.webp",
        text: "Connect your 1 turn/cm twisted 28 AWG JST GH 1.25 mm harness to the FSR400B's 2.54 mm crimped pins using zero-heat female 2.54 mm Dupont pigtails (avoids melting the polyester substrate with a soldering iron!) and insulate cleanly with plain non-adhesive heat-shrink tubing.",
        parts: [],
        hardware: ["4× 2.54 mm female Dupont pigtails", "Twisted 28 AWG GH harness", "Non-adhesive heat-shrink"],
        watchout:
          "Keep twist pitch tight (~1 turn/cm) for -40 to -45 dB servo EMI rejection, and verify the pin junction lies flat against the lateral flank where the sleeve's open 7.2 mm pin bay sits.",
      },
      {
        id: "puck-4",
        title: "Slip On Matching Standard (+X) vs Mirrored (-X) TPU Fingertip Sleeve",
        figure: "puck_assembly_hero.webp",
        text: "Check which TPU sleeve you are holding: hold tip-away with the palmar berry bump facing DOWN — standard (+X) has the open side tail channel on the RIGHT (3×: F1 Thumb, F3 Middle, F4 Ring); mirrored (-X) has it on the LEFT (1×: F2 Index). Align the open channel with the curved FSR tail and slide the TPU sleeve smoothly onto Distal_Shell until seated gently at the nose.",
        parts: [
          "3× fingertip_fsr_sleeve (TPU +X)",
          "1× fingertip_fsr_sleeve_mirror (TPU -X)",
        ],
        hardware: [],
        watchout:
          "Confirm the 2.54 mm pin joint rests cleanly inside the open lateral pin bay (completely off the palmar grasping pad) and the internal Ø4.40 mm actuator boss centers directly over the gold Ø5.08 mm active circle.",
      },
      {
        id: "puck-5",
        title: "Lock Strain Relief with a 2.5 mm Zip Tie Through the 28°-Gabled Collar",
        figure: "puck_assembly_hero.webp",
        text: "Route the twisted 28 AWG cable straight back from the pin bay along the dorsal-lateral shoulder, thread one 2.5 × 100 mm zip tie through the sleeve's 28°-gabled collar tunnel, and cinch snugly without crushing wire insulation. Perform a gentle tug-test: pulling force must transfer into the TPU collar, never into the FSR crimped pins.",
        parts: [],
        hardware: ["4× 2.5 × 100 mm zip ties"],
        watchout:
          "Trim the zip-tie tail completely flush with flush-cutters so sharp plastic tails cannot scratch berries or snag adjacent fingers.",
      },
      {
        id: "puck-6",
        title: "Verify Baseline Preload & Calibrate Every Channel",
        figure: "puck_cross_section_and_print.webp",
        text: "Stream live readings with `fsr-hand stream --units kohm`: confirm a mild steady baseline preload (~20–35 g from the TPU dome sitting on the active zone) that drops smoothly and monotonically on a feather touch. Zero and calibrate each finger in place with `fsr-hand calibrate --channel 1 --out cal.json` (repeat for channels 1–4).",
        parts: [],
        hardware: ["Rev-B2 PCB connected via USB-C"],
        watchout:
          "If a channel reads open-circuit (∞ kΩ) at rest or jumps abruptly at ~20 g, re-seat the sleeve nose to ensure the Ø4.40 mm inner boss contacts the Ø5.08 mm active zone squarely.",
      },
      {
        id: "puck-7",
        title: "Optional Alt A — Standalone Part A TPU Dome Puck (If Skipping Sleeves)",
        figure: "puck_cross_section_and_print.webp",
        text: "If using standalone fsr400b_dome_puck (Ø9.0 × 3.55 mm) instead of slip-on sleeves: mount shim + FSR400B per Steps 1–3, secure the wire around the distal phalanx with a 2.5 mm zip tie, place a tiny Ø3.5 mm dot of ≤0.10 mm film tape ONLY on the center of the Ø4.40 mm boss face, align the 4.80 mm skirt notch with the exiting flex tail (rotate 180° for -X), and press concentrically onto the Ø7.62 mm FSR disc.",
        parts: ["4× fsr400b_dome_puck (Optional TPU)"],
        hardware: ["Ø3.5 mm dot of ≤0.10 mm film tape"],
        watchout:
          "NEVER put adhesive inside the annular air-relief groove or on the Ø7.90 mm alignment skirt — the skirt maintains a 0.05 mm bottom gap to the backing shim so it never shunts force around the active circle!",
      },
      {
        id: "puck-8",
        title: "Optional Alt C — Casting Ultra-Soft Shore 00-30 / 10A Silicone Pucks",
        figure: "puck_cross_section_and_print.webp",
        text: "Spray both printed PETG halves of fsr400b_silicone_mold (Plate 5: base + core lid side-by-side) lightly with mold release, mix two-part platinum-cure silicone (Smooth-On Ecoflex 00-30 or Dragon Skin 10A), slightly overfill both Ø9.0 mm spherical cavities into the overflow moats, flip the core lid 180° onto the two asymmetric diagonal Ø4.0 mm dowel pins, press slowly until air bleeds through the Ø1.40 mm top vents, clamp lightly with two rubber bands in the 45° side chamfers, cure, trim the vent sprue flush inside the relief groove, and bond per Step 7.",
        parts: ["1× fsr400b_silicone_mold (Plate 5 — 2-piece PETG mold)"],
        hardware: ["Platinum-cure silicone (00-30 / 10A)", "Mold release", "2× rubber bands / binder clips"],
        watchout:
          "The two diagonal Ø4.0 mm alignment dowels are asymmetric by design so the core lid can only register in the one exact orientation — never force it backwards.",
      },
    ],
  },

  {
    id: "cam_arm",
    num: "5",
    shortTitle: "Hyperboloid Cam Arm",
    title: "2-DOF 50 cm 3-Rod Ruled-Hyperboloid Carbon-Fiber Camera Arm",
    subtitle:
      "Ultra-rigid, featherweight motorized 50 cm overhead camera boom (Pan ±90° + Pitch 0°–85°) powered by 2× Surpass Hobby S2000ML 20 kg digital metal-gear servos and 3× straight UNCUT Ø2.5 × 500 mm pultruded carbon-fiber rods (zero rod cuts, 1 spare from 4-pack, 0 supports, 85/85 manifold3d clearance checks at 0.000 mm³).",
    platesBadge: "K2 Plus Plate 6 (8/8 parts · 183.95 g · 6h 1m 52s · 0 supports)",
    specs: [
      { k: "Pivot-to-Cam Reach", v: "527 mm", note: "527.25 mm pivot→deck · Pan ±90° · Pitch 0°–85°" },
      { k: "CF Rod Backbone", v: "3× Ø2.5×500 mm", note: "Uncut pultruded CF (0 cuts, 1 spare) · 11.41 g · 4.79° tilt" },
      { k: "Euler Buckling", v: "174.4 N (9.9× SF)", note: "18.4× boost vs 9.46 N unbraced · 17.67 N peak @ 90 g cam" },
      { k: "Pitch Torque Margin", v: "7.09 kgf·cm (3.81×)", note: "0.696 N·m @ 0° (90 g cam) · 3.81× @ 7.4 V · 2.82× @ 6.0 V" },
      { k: "Tip Bending Droop", v: "0.183 mm", note: "90 g webcam @ horizontal 0° · 117.4 g moving boom" },
      { k: "K2 Plus Plate 6", v: "184 g · 6h 02m", note: "183.95 g CR-PETG in 6h 1m 52s · 8/8 parts · 0 supports" },
    ],
    gallery: [
      {
        file: "hyper_arm_assembly_order.webp",
        title: "START HERE — Exact Bracket Order (Root → 1 → 2 → 3 → Tip) & Both Red S2000ML Servos Orientation",
        desc: "Visual cheat-sheet showing all 5 rod brackets in order from bottom servo hub to top camera deck (carved numbers 1, 2, 3 MUST face UP toward the camera!), plus how Pan Servo #1 and Pitch Servo #2 sit inside cam_arm_base and cam_arm_turret.",
      },
      {
        file: "hyper_arm_hero.webp",
        title: "Assembled 2-DOF 50 cm Ruled-Hyperboloid Arm (Home 45° & Overhead 78°)",
        desc: "Left: Home (45°) pose carrying a 1/4\"-20 USB webcam. Right: Overhead (78°) pose with front-cradled AI-Thinker ESP32-CAM. Complete arm mass w/ 2× S2000ML: 362.8 g (excl. camera).",
      },
      {
        file: "hyper_arm_exploded_base.webp",
        title: "Exploded Zero-Cantilever 2-DOF Gimbal (Base, S2000ML Servos & M4 Axle)",
        desc: "Wide Ø54.0 mm concentric base thrust collar + coaxial M4 × 55/60 mm passive pitch axle isolate BOTH red S2000ML servo splines from cantilever bending loads; dual-compatible 25T disc & cross-horn pockets.",
      },
      {
        file: "hyper_arm_lattice_closeup.webp",
        title: "Twisted 3-Rod Hyperboloid Waist, Numbered Rings 1–3 & Universal Tip Head",
        desc: "120° helical twist (R_root=28.0 → Ring 1=18.38 → Ring 2=12.46 / waist 11.61 → Ring 3=12.73 → R_tip=20.0 mm) with 15/15 exact 4.791° tilted Ø2.70 mm bores (verified 2.699 mm) and zero rod bending.",
      },
      {
        file: "hyper_arm_print_layout.webp",
        title: "K2 Plus Plate 6 Zero-Support Print Layout (All 8 Parts · 183.95 g · 6h 1m 52s)",
        desc: "All 8 native .step parts at ZMin = 0.000 mm with 0.0 mm² overhang > 45° (CR-PETG 240/70/35°C, 0.20 mm layers, 4 walls, 25% gyroid, 307 layers, Supports OFF, >68 mm bed margin on all sides).",
      },
    ],
    refTables: [
      {
        title: "Quick-Start: Exact Bracket Stack Order & Red S2000ML Servo Orientation",
        headers: ["Order / Part", "Distance Along Rods", "Which Way It Faces (Orientation Rule)", "How to Spot It"],
        rows: [
          {
            cls: "ag-row-recommended",
            cells: [
              "<strong>Pan Servo #1</strong> (Red <code>S2000ML</code>) → <code>cam_arm_base</code>",
              "Inside base pocket",
              "Drops vertically: <strong>brass 25T spline UP</strong> inside Ø54 mm collar, <strong>cable out rear slot</strong>.",
              "Center to 0° (1500 µs) BEFORE bolting turret",
            ],
          },
          {
            cls: "ag-row-recommended",
            cells: [
              "<strong>Pitch Servo #2</strong> (Red <code>S2000ML</code>) → <code>cam_arm_turret</code>",
              "In <code>+Y</code> turret ear",
              "Slides horizontally: <strong>brass 25T spline INWARD (-Y)</strong> toward center, <strong>cable rearward (-X)</strong>.",
              "Opposite ear takes <code>M4 × 55</code> passive axle bolt",
            ],
          },
          {
            cells: [
              "<strong>#0</strong> <code>cam_arm_hyper_root</code>",
              "<code>0.0 cm</code> (Bottom)",
              "Sits inside turret yoke (25T horn → Servo #2, <code>M4</code> nut → bolt); <strong>3× M3 pinch ears UP</strong>.",
              "3 tilted Ø2.70 mm sockets, 18 mm deep",
            ],
          },
          {
            cells: [
              "<strong>#1</strong> <code>cam_arm_hyper_ring_1</code>",
              "<strong>11.6 cm</strong> above root",
              "<strong>Carved '1' MUST face UP</strong> toward the camera tip! Smooth blank side faces Servo #2.",
              "LARGEST ring (<code>47.0 × 47.1 mm</code>) · outer tab '1'",
            ],
          },
          {
            cells: [
              "<strong>#2</strong> <code>cam_arm_hyper_ring_2</code>",
              "<strong>23.2 cm</strong> above root",
              "<strong>Carved '2' MUST face UP</strong> toward the camera tip! Tightest waist.",
              "<code>43.2 × 37.1 mm</code> · smallest bore circle (24.9 mm)",
            ],
          },
          {
            cells: [
              "<strong>#3</strong> <code>cam_arm_hyper_ring_3</code>",
              "<strong>34.8 cm</strong> above root",
              "<strong>Carved '3' MUST face UP</strong> toward the camera tip! Bores flare back out.",
              "<code>40.4 × 36.2 mm</code> · slightly wider bores (25.5 mm)",
            ],
          },
          {
            cells: [
              "<strong>#4</strong> <code>cam_arm_hyper_tip</code>",
              "<strong>46.4 cm</strong> (Top end)",
              "<strong>3 zip-tie rod sockets face DOWN</strong> onto rod tips (16 mm deep); flat 1/4\"-20 camera plate UP.",
              "Flat square camera deck + front ESP32-CAM cradle",
            ],
          },
        ],
      },
      {
        title: "Fasteners, Hardware & Power BOM (Complete 2-DOF Hyperboloid Arm)",
        headers: ["Qty", "Fastener / Hardware", "Where Used", "Notes & Safety"],
        rows: [
          {
            cls: "ag-row-recommended",
            cells: [
              "<strong>3</strong>",
              "<code>Ø2.5 × 500 mm</code> pultruded CF rods",
              "Full ruled-hyperboloid lattice (root → rings 1–3 → tip)",
              "<strong>ZERO cuts!</strong> 11.41 g total · leaves 1 spare rod from 4-pack",
            ],
          },
          {
            cells: [
              "<strong>2</strong>",
              "Surpass Hobby <code>S2000ML</code> 20 kg servo",
              "Pan Servo #1 (<code>cam_arm_base</code>) + Pitch Servo #2 (<code>cam_arm_turret</code>)",
              "40.4 × 20.0 × 43.5 mm · 25T spline · ≥27 kgf·cm @ 7.4 V (20 @ 6.0 V)",
            ],
          },
          {
            cells: [
              "<strong>2</strong>",
              "<code>Ø20 mm</code> aluminum <code>25T</code> clamp disc",
              "Turret pan recess + Root hub +Y pitch recess",
              "Or stock 25T 4-arm plastic cross horns (both pockets built in; alu disc recommended)",
            ],
          },
          {
            cells: [
              "<strong>11</strong>",
              "<code>M3 × 16 mm</code> SHCS + <code>11×</code> DIN 934 M3 nuts",
              "4× Pan servo + 4× Pitch servo + 3× Root hub rod pinch clamps",
              "Single standard M3 fastener length across the entire arm",
            ],
          },
          {
            cells: [
              "<strong>8 + 2</strong>",
              "<code>M3 × 10–12 mm</code> screws + <code>2×</code> M3 spline screws",
              "4× Pan 25T disc + 4× Pitch 25T disc (R = 7.0 mm BCD)",
              "Use M2/M2.5 screws if mounting stock plastic 4-arm cross horns",
            ],
          },
          {
            cells: [
              "<strong>1</strong>",
              "<code>M4 × 55 mm</code> (or <code>M4 × 60</code>) bolt + nut + 2× washers",
              "Coaxial passive pitch pivot (-Y turret ear → root hub)",
              "1 washer under head (Y=-38) + 1 thrust washer in 1 mm ear/hub gap; extra washers for M4×60",
            ],
          },
          {
            cells: [
              "<strong>4</strong>",
              "<code>M4</code> bolts <em>(or workbench C-clamp)</em>",
              "<code>cam_arm_base</code> 44 × 44 mm flange square",
              "Bolts straight onto <code>rover_cage</code> decks or bench plate",
            ],
          },
          {
            cells: [
              "<strong>12–14</strong>",
              "Mini <code>2.5 × 100 mm</code> nylon zip ties",
              "9× Rings 1–3 flexure locks + 3× Tip locks + 2× ESP32-CAM / cable",
              "Zero glue required (thin CA optional on rod ends)",
            ],
          },
          {
            cls: "ag-row-warn",
            cells: [
              "<strong>1</strong>",
              "Dedicated <code>6.0–7.4 V ≥ 3 A</code> UBEC <em>(5 A rec.)</em>",
              "External servo power rail for both <code>S2000ML</code> servos",
              "<strong>NEVER power 20 kg servos from Pi 5 V!</strong> Peak draw 2.5–3.5 A; share GND only with Pi",
            ],
          },
        ],
      },
      {
        title: "Raspberry Pi Hardware PWM Wiring (50 Hz) & Analytic Hyperboloid Stations",
        headers: ["Axis / Station", "Pi Pin / Boom Z", "Spec / Radius", "Presets, Range & Notes"],
        rows: [
          {
            cls: "ag-row-recommended",
            cells: [
              "<strong>Pan Servo #1</strong> (Base)",
              "<code>GPIO12</code> · <strong>Pin 32</strong> (<code>pwmchip0/pwm0</code>)",
              "<code>-90° .. +90°</code> · <code>500–2500 µs</code>",
              "ALT0 · Center <code>0° = 1500 µs</code> · Boot relaxed (<code>enable = 0</code>)",
            ],
          },
          {
            cls: "ag-row-recommended",
            cells: [
              "<strong>Pitch Servo #2</strong> (Yoke)",
              "<code>GPIO13</code> · <strong>Pin 33</strong> (<code>pwmchip0/pwm1</code>)",
              "<code>0° .. 85°</code> · <code>500–2500 µs</code>",
              "Presets: <strong>Forward 20°</strong> · <strong>Home 45°</strong> · <strong>Overhead 75°</strong>",
            ],
          },
          {
            cls: "ag-row-warn",
            cells: [
              "<strong>Servo V+ &amp; GND</strong>",
              "External <code>6.0–7.4 V ≥ 3 A</code> UBEC (<code>5 A</code> rec.)",
              "Common <code>GND</code> → Pi Pin 34 / 39",
              "<strong>NO Pi 5 V!</strong> Overlay: <code>dtoverlay=pwm-2chan,pin=12,func=4,pin2=13,func2=4</code>",
            ],
          },
          {
            cells: [
              "<strong>Root Seat</strong> (<code>t = 0</code>)",
              "<code>Z = 24.00 mm</code> (exit <code>42.00</code>)",
              "<strong>R = 28.00 mm</strong> · <code>60°, 180°, 300°</code>",
              "18.0 mm blind tilted Ø2.70 mm sockets + 3× M3 pinch locks",
            ],
          },
          {
            cells: [
              "<strong>Ring 1</strong> (25% span)",
              "<code>Z = 158.06 mm</code>",
              "<strong>R = 18.38 mm</strong> (47.0 mm OD)",
              "Marked <code>1</code> (face UP) · widest ring, converging toward waist",
            ],
          },
          {
            cells: [
              "<strong>Ring 2</strong> (50% span)",
              "<code>Z = 274.13 mm</code>",
              "<strong>R = 12.46 mm</strong> (43.2 × 37.1)",
              "Marked <code>2</code> (face UP) · tightest waist (<code>r_min = 11.61 mm</code> @ Z=328)",
            ],
          },
          {
            cells: [
              "<strong>Ring 3</strong> (75% span)",
              "<code>Z = 390.19 mm</code>",
              "<strong>R = 12.73 mm</strong> (40.4 × 36.2)",
              "Marked <code>3</code> (face UP) · bores flare outward toward tip",
            ],
          },
          {
            cells: [
              "<strong>Tip Seat</strong> (<code>t = 1</code>)",
              "<code>Z = 522.25 mm</code> (deck <code>527.25</code>)",
              "<strong>R = 20.00 mm</strong> · <code>180°, 300°, 60°</code>",
              "16.0 mm sockets · 1/4\"-20 + 27 mm M2 UVC + front ESP32-CAM cradle",
            ],
          },
        ],
      },
    ],
    steps: [
      {
        id: "cam-1",
        title: "Print & Test cam_arm_rod_fit_gauge First (~8 min on K2 Plus)",
        figure: "hyper_arm_print_layout.webp",
        text: "Test your actual Ø2.5 mm pultruded carbon-fiber rods in the four labeled bores (+05, +15, +25, +35 → Ø2.55–2.85 mm) and press a DIN 934 M3 hex nut into the M3 trap on cam_arm_rod_fit_gauge before committing to Plate 6. Default nominal clearance is +0.20 mm (Ø2.70 mm across all 15 analytically tilted bores, verified at 2.699 mm).",
        parts: ["1× cam_arm_rod_fit_gauge (Plate 6)"],
        hardware: ["Ø2.5 × 500 mm pultruded CF rods", "1× DIN 934 M3 hex nut"],
        watchout:
          "Aim for a smooth, zero-wobble slip fit — if your rods or PETG print run tight/loose, adjust ROD_CLEARANCE in hardware/mechanical/cam_arm_hyperboloid/src/params.py before printing the full Plate 6 sheet (183.95 g in 6h 1m 52s, Supports OFF).",
      },
      {
        id: "cam-2",
        title: "Seat Captive M3 Nuts, Mount Pan Servo #1 & Center to 1500 µs (0°)",
        figure: "hyper_arm_exploded_base.webp",
        text: "Slide 4× DIN 934 M3 hex nuts into the side-entry gabled traps on cam_arm_base. Feed Pan Servo #1's uncut 3-pin JR servo plug straight out the rear 9.2 × 13.5 mm wire tunnel, drop the S2000ML into the 40.8 × 20.4 mm pocket (output spline centered inside the Ø54.0 mm thrust collar!), and fasten evenly with 4× M3 × 16 mm SHCS. Energize the servo from your external 6.0–7.4 V UBEC and command Pan Servo #1 to exact center 0° (1500 µs PWM) BEFORE bolting on the pan horn.",
        parts: ["1× cam_arm_base (Plate 6)"],
        hardware: [
          "1× S2000ML Pan Servo #1",
          "4× M3 × 16 SHCS + 4× M3 hex nuts",
          "External 6.0–7.4 V ≥ 3 A UBEC",
        ],
        watchout:
          "CENTER SERVOS BEFORE BOLTING HORNS & NEVER USE PI 5 V: Always center Pan Servo #1 (1500 µs / 0°) and Pitch Servo #2 (45° Home) on an external 6.0–7.4 V (≥ 3 A, 5 A rec.) UBEC BEFORE installing 25T horns so the boom cannot slam into mechanical stops — NEVER power 20 kg servos from Raspberry Pi 5 V!",
        danger: true,
      },
      {
        id: "cam-3",
        title: "Assemble Pan Turntable (cam_arm_turret) & Horizontal Pitch Servo #2",
        figure: "hyper_arm_exploded_base.webp",
        text: "Seat the Ø20 mm aluminum 25T clamp disc (strongly recommended for zero backlash) or stock 4-arm plastic cross horn into cam_arm_turret's underside recess and fasten from above with 4× M3 × 10–12 mm screws (R = 7.0 mm BCD). Press 4× DIN 934 M3 hex nuts into the inner hex traps of the +Y active pitch ear, slide Pitch Servo #2 horizontally into the open-top U-pocket from +Y (output spline pointing INWARD -Y toward yoke center, wire exiting rearward -X), and fasten 4× M3 × 16 mm SHCS. Apply a tiny smear of PTFE/silicone grease to cam_arm_base's Ø54.0 mm thrust track, slip cam_arm_turret onto Pan Servo #1's centered 25T spline, tighten the center M3 spline screw through the Ø6.8 mm access bore, and command Pitch Servo #2 to Home (45°) before attaching the root hub.",
        parts: ["1× cam_arm_turret (Plate 6)"],
        hardware: [
          "1× S2000ML Pitch Servo #2",
          "1× Ø20 mm 25T alu clamp disc (or cross horn)",
          "4× M3 × 16 + 4× M3 nuts",
          "4× M3 × 10–12 + 1× M3 spline screw",
        ],
        watchout:
          "ORIENTATION CHECK: Pitch Servo #2 MUST sit horizontally with its 25T spline pointing INWARD (-Y) toward the center of cam_arm_turret and its cable exiting REARWARD (-X) so the boom pitches cleanly from 0° to 85° without pinching wires.",
      },
      {
        id: "cam-4",
        title: "Install Dual-Supported Root Hub & Coaxial M4 × 55/60 Passive Pivot Bolt",
        figure: "hyper_arm_exploded_base.webp",
        text: "Bolt the second 25T aluminum clamp disc (or ±45°-rotated 4-arm cross horn) into cam_arm_hyper_root's +Y pocket using 4× M3 × 10–12 mm screws accessed through the open bottom hardware bay. Drop 1× DIN 934 M4 hex nut (or nyloc) into the internal M4 trap behind the -Y passive bore, and pre-seat 3× M3 hex nuts + loose M3 × 16 screws into the 3 upper rod pinch ears. Slip cam_arm_hyper_root onto Pitch Servo #2's 25T spline with the boom angled at 45° Home, reach straight through the empty -Y turret ear hole with a 2.5 mm hex driver to tighten the M3 spline retention screw, then pass the M4 × 55 mm (or M4 × 60 mm + extra washers under head) bolt + washer through the -Y ear, place 1× M4 thrust washer in the 1.0 mm gap between ear & hub, and thread into the internal M4 nut until snug with zero axial play while pitching freely.",
        parts: ["1× cam_arm_hyper_root (Plate 6)"],
        hardware: [
          "1× Ø20 mm 25T alu clamp disc + 4× M3 × 10–12",
          "1× M3 spline screw",
          "1× M4 × 55/60 bolt + M4 nut + 2× M4 washers",
          "3× M3 × 16 + 3× M3 nuts (pinch ears)",
        ],
        watchout:
          "ASSEMBLY ORDER: Tighten the center M3 servo spline screw through the open -Y ear BEFORE inserting the coaxial M4 passive pivot bolt! Confirm the root hub pivots effortlessly by hand with zero binding — the coaxial M4 axle carries boom bending so the servo spline sees pure torsion.",
      },
      {
        id: "cam-5",
        title: "Thread the 3 Carbon Rods Through All 5 Brackets in Exact Order (Root → 1 → 2 → 3 → Tip)",
        figure: "hyper_arm_assembly_order.webp",
        text: "Wipe all 3× uncut Ø2.5 × 500 mm rods with IPA. Thread the 5 brackets in STRICT order from base to tip: (0) First bottom all 3 rods 18 mm deep into cam_arm_hyper_root and tighten its 3× M3 × 16 pinch screws evenly. (1) Slide cam_arm_hyper_ring_1 (largest, 47 mm wide) down to 11.6 cm above the root shoulder with its carved '1' facing UP toward the camera! (2) Next slide cam_arm_hyper_ring_2 (tightest waist, 43.2 × 37.1 mm) to 23.2 cm above root with carved '2' facing UP! (3) Next slide cam_arm_hyper_ring_3 (40.4 × 36.2 mm, bores slightly wider than Ring 2) to 34.8 cm above root with carved '3' facing UP! (4) Finally press cam_arm_hyper_tip onto the top ends (the 3 zip-tie rod sockets MUST face DOWN toward the rods, flat 1/4\"-20 camera plate facing UP!). Lock Rings 1–3 (9× ties) and Tip (3× ties) with 12× mini 2.5 × 100 mm zip ties.",
        parts: [
          "1× cam_arm_hyper_root (0 cm — M3 pinch ears UP)",
          "1× cam_arm_hyper_ring_1 (11.6 cm — carved '1' UP)",
          "1× cam_arm_hyper_ring_2 (23.2 cm — carved '2' UP)",
          "1× cam_arm_hyper_ring_3 (34.8 cm — carved '3' UP)",
          "1× cam_arm_hyper_tip (46.4 cm — zip ears DOWN)",
        ],
        hardware: [
          "3× uncut Ø2.5 × 500 mm CF rods",
          "12× mini 2.5 × 100 mm zip ties",
          "Isopropyl alcohol wipe",
        ],
        watchout:
          "NO CONFUSION RULE: All three rings (1 → 2 → 3) MUST have their carved number ('1', '2', '3') on the outer tab facing UP toward the camera tip! Because the 3 straight rods twist in a hyperboloid (4.8° tilt), an upside-down or swapped Ring 2 vs Ring 3 won't line up smoothly without binding — test-slide cleanly before zip-tying!",
      },
      {
        id: "cam-6",
        title: "Mount Camera (Webcam / UVC / ESP32-CAM) & Route Cable Through Central Spine",
        figure: "hyper_arm_hero.webp",
        text: "Mount a 1/4\"-20 tripod webcam (Logitech QuickCam / EMEET C960 / PIXY 2K) with a thumbscrew inside the open Ø31 mm tip bay, a 32 × 32 mm UVC board via 4× M2 × 6 screws (27 mm square), and/or snap an AI-Thinker ESP32-CAM (27.0 × 40.5 mm) into the front +X clip-on cradle with 2× 2.5 mm zip ties. Snap the camera cable straight through the central Ø8.6 mm snap-in cable loops in Rings 3 → 2 → 1, down through cam_arm_hyper_root's central Ø12 mm bore, and out the rear -X exit with a gentle slack service loop across the pitch pivot. Bolt cam_arm_base's 44 × 44 mm M4 square onto rover_cage (or C-clamp to a workbench).",
        parts: ["1× cam_arm_hyper_tip + cam_arm_base (assembled)"],
        hardware: [
          "1× 1/4\"-20 thumbscrew (or 4× M2 × 6)",
          "2× 2.5 mm zip ties (ESP32-CAM / cable)",
          "4× M4 flange bolts (or C-clamp)",
        ],
        watchout:
          "Sweep Pan (-90°..+90°) and Pitch (0°..85°) gently by hand (servos relaxed) to confirm the camera USB/power cable and Pitch Servo #2 lead never pull taut at any extreme pose; trim all zip-tie tails flush.",
      },
      {
        id: "cam-7",
        title: "Wire Raspberry Pi Hardware PWM (GPIO12/13) & External 6.0–7.4 V UBEC, Then Test Live",
        figure: "hyper_arm_hero.webp",
        text: "Connect Pan Servo #1 signal wire to GPIO12 (Pin 32, pwmchip0/pwm0) and Pitch Servo #2 signal wire to GPIO13 (Pin 33, pwmchip0/pwm1) with dtoverlay=pwm-2chan,pin=12,func=4,pin2=13,func2=4 enabled in /boot/firmware/config.txt. Power BOTH servo V+ (red) wires exclusively from a dedicated 6.0–7.4 V ≥ 3 A switching UBEC (5 A recommended) and join UBEC GND + Servo GND + Raspberry Pi GND cleanly. Switch to LIVE OPS → 2-DOF Camera Boom, confirm PWM READY, verify Home (0°, 45°), Forward (0°, 20°), and Overhead (0°, 75°) presets, and confirm Relax sets enable = 0.",
        parts: [],
        hardware: [
          "Dedicated 6.0–7.4 V ≥ 3 A UBEC (5 A rec.)",
          "Pi GPIO12 (Pin 32) = Pan signal",
          "Pi GPIO13 (Pin 33) = Pitch signal",
          "Common GND jumper to Pi header",
        ],
        watchout:
          "CRITICAL POWER SAFETY: NEVER connect S2000ML servo V+ (red wire) to the Raspberry Pi 5 V header! Two 20 kg metal-gear servos pull 2.5–3.5 A peak during starts/stalls and will instantly brown out the Pi and corrupt the SD card. Connect ONLY common GND + GPIO12/GPIO13 PWM signals to the Pi!",
        danger: true,
      },
    ],
  },
];

// ============================================================================
// ALL 31 PRINTED PARTS CATALOG ("Which part is in my hand?")
// ============================================================================

const LOOKALIKE_GUIDES = [
  {
    title: "cage_corner_foot vs cage_corner_top (8× orange corner blocks)",
    body: "Look at the <strong>3 square-flange holes</strong>: <strong>HEXAGONAL nut pockets</strong> = <code>cage_corner_top</code> (44.0 mm tall, bolts under top deck). <strong>ROUND through-holes</strong> = <code>cage_corner_foot</code> (46.0 mm tall, bolts onto bottom deck).",
  },
  {
    title: "fsr_saddle_original vs fsr_saddle_enhanced",
    body: "Measure your Amazing Hand wrist interface depth: <strong>17.2 mm</strong> = Original (Plate 2a, <code>78.7 mm</code> wide); <strong>22.2 mm</strong> = Enhanced (Plate 2b, <code>79.2 mm</code> wide). Front pegs S3/S4 differ by up to 0.8 mm.",
  },
  {
    title: "camera_bracket_32mm_25deg vs 45deg",
    body: "Set both flat on their mounting bases: <strong>25°</strong> stands <strong>more upright & taller</strong> (<code>22.9 mm</code> high, <code>42.9 mm</code> long); <strong>45°</strong> leans further back cleanly at 45° (<strong>shorter & longer</strong>, <code>19.7 mm</code> high, <code>48.3 mm</code> long).",
  },
  {
    title: "fingertip_fsr_sleeve (+X) vs _mirror (-X) (soft TPU caps)",
    body: "Hold fingertip nose pointing AWAY with the palmar berry bump facing DOWN: <strong>+X standard (3×)</strong> has the open side tail slot & zip-tie boss on the <strong>RIGHT</strong> (F1/F3/F4); <strong>-X mirror (1×)</strong> has them on the <strong>LEFT</strong> (F2 Index).",
  },
  {
    title: "Ring 1 vs Ring 2 vs Ring 3 (cam_arm_hyper_ring_1/2/3)",
    body: "Check the <strong>embossed/debossed number (<code>1</code>, <code>2</code>, or <code>3</code>)</strong> on the outer tab (always faces UP toward tip!) &amp; rod-hole circle radius: <strong>Ring 1</strong> is widest (<code>R = 18.38 mm</code>, <code>47.0 × 47.1 mm</code>, 25% span); <strong>Ring 2</strong> is the tightest hourglass waist (<code>R = 12.46 mm</code>, <code>43.2 × 37.1 mm</code>, 50% span); <strong>Ring 3</strong> flares outward (<code>R = 12.73 mm</code>, <code>40.4 × 36.2 mm</code>, 75% span).",
  },
];

const PARTS_CATALOG = [
  // ---- ROVER CAGE (6 parts) ----
  {
    file: "cage_top_deck.step",
    name: "Rover Cage Top Deck (SO-101 Platform)",
    kit: "cage",
    kitLabel: "Buggy / Rover Cage",
    stepId: "cage-6",
    stepLabel: "Steps 3, 6–7",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "4a",
    plateLabel: "Plate 4a",
    dims: "220.0 × 190.0 × 38.0 mm",
    mass: "209.1 g",
    qty: "1",
    figure: "cage_exploded_detail.webp",
    cue: "Largest dark/orange ribbed plate with a smooth flat PEI top, 11 mm tall waffle torsion ribs underneath, 4 curved M4 arc-slots in the center for SO-101, and ONE tall 38 mm split pinch tube collar sticking out of the rear underside.",
  },
  {
    file: "cage_bottom_deck.step",
    name: "Rover Cage Bottom Deck (Absima Chassis Plate)",
    kit: "cage",
    kitLabel: "Buggy / Rover Cage",
    stepId: "cage-4",
    stepLabel: "Step 4 & 7",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "4b",
    plateLabel: "Plate 4b",
    dims: "224.0 × 160.0 × 6.0 mm",
    mass: "132.0 g (116.5 g K2+)",
    qty: "1",
    figure: "cage_print_layout.webp",
    cue: "Completely flat 6.0 mm thick rectangular plate (NO tall ribs or collar!) with two big side weight-relief oval windows, 8 long chassis mounting slots in the center, 4 central 22 mm Velcro strap slots, and front/rear ESP32-CAM hole pairs at both ends.",
  },
  {
    file: "cage_corner_foot.step",
    name: "Cage Corner Foot (Lower Pillar Socket)",
    kit: "cage",
    kitLabel: "Buggy / Rover Cage",
    stepId: "cage-4",
    stepLabel: "Steps 3–5",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "4a",
    plateLabel: "Plate 4a",
    dims: "45.5 × 45.5 × 46.0 mm",
    mass: "26.9 g",
    qty: "4",
    figure: "cage_exploded_detail.webp",
    cue: "44 × 44 mm square flange + Ø14.20 mm vertical split pinch barrel (2× M3 ears at +45°) + 2 orthogonal M3 clevis ears. DISTINGUISHING CUE: 46.0 mm tall and its 3 square-flange mounting holes are PLAIN ROUND holes (NO hex nut traps!).",
  },
  {
    file: "cage_corner_top.step",
    name: "Cage Corner Top (Upper Pillar Socket)",
    kit: "cage",
    kitLabel: "Buggy / Rover Cage",
    stepId: "cage-5",
    stepLabel: "Steps 3, 5–6",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "4a",
    plateLabel: "Plate 4a",
    dims: "45.5 × 45.5 × 44.0 mm",
    mass: "26.2 g",
    qty: "4",
    figure: "cage_exploded_detail.webp",
    cue: "Almost identical twin to cage_corner_foot, EXCEPT 2 mm shorter (44.0 mm tall) and its 3 square-flange holes have RECESSED HEXAGONAL M3 NUT POCKETS (captive DIN 934 nut traps) on the flange face so cage_top_deck bolts cleanly from above!",
  },
  {
    file: "cage_tube_clevis.step",
    name: "Axial CF Diagonal Strut Clevis",
    kit: "cage",
    kitLabel: "Buggy / Rover Cage",
    stepId: "cage-5",
    stepLabel: "Steps 3 & 5",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "4a",
    plateLabel: "Plate 4a",
    dims: "29.8 × 20.6 × 45.0 mm",
    mass: "12.3 g",
    qty: "6 (4 for Cfg B)",
    figure: "cage_exploded_detail.webp",
    cue: "Compact 45 mm rod-end fitting with a 28 mm deep Ø14.20 mm single-bolt split tube socket on one end and a 45°-gabled twin-ear U-fork (6.0 mm gap with M3 cross-pin hole) on the other end. Pins diagonal CF struts onto corner lugs.",
  },
  {
    file: "cage_diag_brace_clip.step",
    name: "Mid-Pillar Diagonal X-Brace Clip",
    kit: "cage",
    kitLabel: "Buggy / Rover Cage",
    stepId: "cage-5",
    stepLabel: "Step 5 (Optional)",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "OPTIONAL",
    plate: "4a",
    plateLabel: "Plate 4a",
    dims: "42.0 × 20.6 × 22.0 mm",
    mass: "9.6 g",
    qty: "4 (optional 2–4)",
    figure: "cage_detail_closeup.webp",
    cue: "Short 22 mm tall pass-through Ø14.20 mm split collar with ONE M3 pinch bolt on one side (+X) and a single chamfered 5.4 mm-thick M3 clevis tab protruding opposite (-X). Slides anywhere on the vertical pillars for paracord / M3-rod X-ties.",
  },

  // ---- CAMERA MAST (8 parts) ----
  {
    file: "cf_mast_fit_gauge.step",
    name: "Carbon-Tube OD / ID Calibration Fit Gauge",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-1",
    stepLabel: "Step 1 (Print First!)",
    material: "PETG",
    profile: "PETG 3-wall (P1)",
    priority: "PRINT FIRST",
    plate: "1",
    plateLabel: "Plate 1",
    dims: "116.0 × 24.0 × 11.0 mm",
    mass: "10.9 g",
    qty: "1",
    figure: "mast_parts_closeup.webp",
    cue: "Flat 116 mm ruler-like test bar with 4 circular Ø14 mm bores embossed '+05  +15  +25  +35' and 2 short hollow upright pegs embossed '-35  -20' at one end. Test your real 14×12 mm carbon tubes here first!",
  },
  {
    file: "cf_mast_base.step",
    name: "Gusseted Camera Mast Base Mount",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-3",
    stepLabel: "Mast Step 3 / Cage Step 4",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "3",
    plateLabel: "Plate 3",
    dims: "62.0 × 62.0 × 58.0 mm",
    mass: "39.9 g",
    qty: "1",
    figure: "mast_parts_closeup.webp",
    cue: "Large 62 × 62 mm square flanged baseplate (bigger than cage corner feet!) with 6× Ø4.4 mm holes (4 corners + 2 centerline for 2020 extrusion), 3 tall triangular buttress fins on the back, NO clevis lugs, and a deep 50 mm dual-M3 pinch socket.",
  },
  {
    file: "cf_mast_coupler.step",
    name: "Inline Dual-Pinch Mast Tube Coupler",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-5",
    stepLabel: "Step 5",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "3",
    plateLabel: "Plate 3",
    dims: "29.8 × 20.6 × 84.0 mm",
    mass: "29.3 g",
    qty: "1 (2 for 3-tube)",
    figure: "mast_exploded_coupler.webp",
    cue: "Tall 84.0 mm cylindrical split sleeve with 4× M3 hex nut pockets stacked vertically and an unmistakable 45° V-CHEVRON NOTCH cut right through the middle of the pinch ears (Z = 42 mm) decoupling lower & upper clamps.",
  },
  {
    file: "cf_mast_spigot.step",
    name: "Internal Cross-Ply Alignment Spigot",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-5",
    stepLabel: "Step 5 (Optional)",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "OPTIONAL",
    plate: "3",
    plateLabel: "Plate 3",
    dims: "64.0 × 11.6 × 9.8 mm",
    mass: "6.1 g",
    qty: "1 (optional)",
    figure: "mast_parts_closeup.webp",
    cue: "64 mm long hollow cylindrical dowel (Ø11.65 mm OD, Ø5 mm center hole) with 45° tapered bullet chamfers at both ends and ONE flat-sliced side (43° bed flat from horizontal printing). Slides inside two joined CF tubes.",
  },
  {
    file: "cf_mast_camera_head.step",
    name: "Rigid 48.4° Simulator-Matched Camera Head",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-6",
    stepLabel: "Step 6",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "PICK ONE",
    plate: "3",
    plateLabel: "Plate 3",
    dims: "75.0 × 38.0 × 40.0 mm",
    mass: "36.8 g",
    qty: "1 (rigid alt)",
    figure: "mast_camera_heads.webp",
    cue: "Chunky single-piece wedge block: pass-through Ø14.20 mm dual-M3 clamp on the rear and a steep fixed 48.4° downward-sloped camera pad in front with a central 1/4\"-20 oval slot, 4 tiny M2 pilot holes (27 mm square), and an open 29 mm underside bay.",
  },
  {
    file: "cf_mast_camera_tilt_clamp.step",
    name: "Adjustable 0°–60° Tilt Clevis Clamp",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-6",
    stepLabel: "Step 6 (Tilt Alt)",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "OPTIONAL",
    plate: "3",
    plateLabel: "Plate 3",
    dims: "56.1 × 23.0 × 36.0 mm",
    mass: "23.8 g",
    qty: "1 (tilt alt)",
    figure: "mast_camera_heads.webp",
    cue: "36 mm tall pass-through Ø14.20 mm dual-M3 tube clamp with twin forward clevis ears (13 mm gap) featuring a round M3 pivot hole at top and a CURVED 0°–60° ARC-LOCK SLOT below it with an engraved 48.4° tick mark.",
  },
  {
    file: "cf_mast_camera_tilt_plate.step",
    name: "Adjustable Tilt Clevis Camera Plate",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-6",
    stepLabel: "Step 6 (Tilt Alt)",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "OPTIONAL",
    plate: "3",
    plateLabel: "Plate 3",
    dims: "55.0 × 38.0 × 31.3 mm",
    mass: "11.9 g",
    qty: "1 (tilt alt)",
    figure: "mast_camera_heads.webp",
    cue: "Flat 55 × 38 × 5 mm rectangular camera tray (central 1/4\"-20 slot + 4× M2 pilot holes on 27 mm square) with a single 12.4 mm-wide T-shaped central clevis tongue underneath carrying 2 parallel M3 cross-holes.",
  },
  {
    file: "cf_mast_cable_clip.step",
    name: "Snap-On Ø14 mm USB Cable Clip",
    kit: "mast",
    kitLabel: "Camera Mast",
    stepId: "mast-6",
    stepLabel: "Step 6",
    material: "PETG",
    profile: "PETG 4-wall",
    priority: "CORE",
    plate: "3",
    plateLabel: "Plate 3",
    dims: "26.5 × 18.9 × 12.0 mm",
    mass: "2.4 g",
    qty: "4",
    figure: "mast_parts_closeup.webp",
    cue: "Tiny 12 mm tall open C-shaped spring clip (245° wrap with flared scratch-free lips) with a smaller side-entry Ø5.2 mm USB cable hook and zip-tie slot molded onto its back.",
  },

  // ---- HAND SADDLE (4 parts) ----
  {
    file: "fsr_saddle_original.step",
    name: "Dorsal Hand Saddle — ORIGINAL (17.2 mm Wrist)",
    kit: "saddle",
    kitLabel: "Hand Saddle & Wrist Cam",
    stepId: "saddle-1",
    stepLabel: "Steps 1–6",
    material: "PETG",
    profile: "PETG 3-wall",
    priority: "PICK ONE",
    plate: "2a",
    plateLabel: "Plate 2a",
    dims: "78.7 × 99.5 × 60.0 mm",
    mass: "22.6 g",
    qty: "1 (if 17.2 mm)",
    figure: "saddle_print_layout.webp",
    cue: "Contoured waffle-ribbed dorsal shell with 4× Ø4.8 mm locator pegs underneath, a long 60 mm L-shaped U-channel THUMB CABLE ARM projecting from the left-rear edge, flat PCB seat w/ 2 USB leg reliefs, and 5 insert holes. Width = 78.7 mm (Original Amazing Hand 17.2 mm wrist).",
  },
  {
    file: "fsr_saddle_enhanced.step",
    name: "Dorsal Hand Saddle — ENHANCED (22.2 mm Wrist)",
    kit: "saddle",
    kitLabel: "Hand Saddle & Wrist Cam",
    stepId: "saddle-1",
    stepLabel: "Steps 1–6",
    material: "PETG",
    profile: "PETG 3-wall",
    priority: "PICK ONE",
    plate: "2b",
    plateLabel: "Plate 2b",
    dims: "79.2 × 99.5 × 60.0 mm",
    mass: "22.5 g",
    qty: "1 (if 22.2 mm)",
    figure: "saddle_print_layout.webp",
    cue: "Same visual silhouette as fsr_saddle_original (with 60 mm thumb arm & 4 locator pegs), tailored to Amazing Hand Enhanced (22.2 mm wrist): slightly wider (79.2 vs 78.7 mm) with S3/S4 front pegs shifted up to 0.8 mm to match Enhanced top-shell curvature.",
  },
  {
    file: "camera_bracket_32mm_25deg.step",
    name: "32 × 32 mm Wrist Camera Bracket (25° Approach)",
    kit: "saddle",
    kitLabel: "Hand Saddle & Wrist Cam",
    stepId: "saddle-7",
    stepLabel: "Step 7",
    material: "PETG",
    profile: "PETG 3-wall",
    priority: "PICK ONE",
    plate: "2a",
    plateLabel: "Plate 2a & 2b",
    dims: "33.0 × 42.9 × 22.9 mm",
    mass: "6.0 g",
    qty: "1",
    figure: "saddle_print_layout.webp",
    cue: "Open 33 × 33 mm square camera frame (18 mm center window + 4 corner M2 standoffs) angled steeply upright on a 2-hole M3 baseplate. DISTINGUISHING CUE: Taller (22.9 mm) and more upright (25° forward pitch) than the 45° bracket.",
  },
  {
    file: "camera_bracket_32mm_45deg.step",
    name: "32 × 32 mm Wrist Camera Bracket (45° Grasp)",
    kit: "saddle",
    kitLabel: "Hand Saddle & Wrist Cam",
    stepId: "saddle-7",
    stepLabel: "Step 7",
    material: "PETG",
    profile: "PETG 3-wall",
    priority: "PICK ONE",
    plate: "2a",
    plateLabel: "Plate 2a & 2b",
    dims: "33.0 × 48.3 × 19.7 mm",
    mass: "6.1 g",
    qty: "1",
    figure: "saddle_print_layout.webp",
    cue: "Same 33 × 33 mm 4-standoff square frame, leaning further back at an exact 45° angle with a K1-trimmed rear base (3.00 mm clear of Rev-B2 PCB). DISTINGUISHING CUE: Shorter (19.7 mm) and longer footprint (48.3 mm) than 25°.",
  },

  // ---- FSR FINGERTIP PUCK (5 parts) ----
  {
    file: "fingertip_fsr_sleeve.step",
    name: "Slip-On TPU Fingertip Sleeve — Standard (+X Right Exit)",
    kit: "puck",
    kitLabel: "FSR Fingertip Pucks",
    stepId: "puck-4",
    stepLabel: "Steps 4–5",
    material: "TPU",
    profile: "TPU 85A–95A",
    priority: "CORE",
    plate: "TPU",
    plateLabel: "TPU Batch",
    dims: "26.8 × 27.4 × 30.8 mm",
    mass: "4.3 g",
    qty: "3 (+1 spare)",
    figure: "puck_assembly_hero.webp",
    cue: "Soft rubbery thimble cap shaped to Amazing Hand Distal_Shell with an internal Ø4.40 mm boss inside the palmar wall. DISTINGUISHING CUE: Hold nose pointing AWAY & palmar berry dome DOWN → open flex-tail slot & zip-tie boss are on the RIGHT (+X). Fits F1 Thumb, F3 Middle, F4 Ring.",
  },
  {
    file: "fingertip_fsr_sleeve_mirror.step",
    name: "Slip-On TPU Fingertip Sleeve — Mirrored (-X Left Exit)",
    kit: "puck",
    kitLabel: "FSR Fingertip Pucks",
    stepId: "puck-4",
    stepLabel: "Steps 4–5",
    material: "TPU",
    profile: "TPU 85A–95A",
    priority: "CORE",
    plate: "TPU",
    plateLabel: "TPU Batch",
    dims: "26.8 × 27.4 × 30.8 mm",
    mass: "4.3 g",
    qty: "1 (+1 spare)",
    figure: "puck_assembly_hero.webp",
    cue: "Exact mirror twin of fingertip_fsr_sleeve. DISTINGUISHING CUE: Hold nose pointing AWAY & palmar berry dome DOWN → open flex-tail slot & zip-tie boss are on the LEFT (-X). Goes on F2 Index (Right Hand) to keep Index–Middle pinch gap 100% clear!",
  },
  {
    file: "fsr400b_dome_puck.step",
    name: "Standalone TPU FSR400B Dome Puck (Part A)",
    kit: "puck",
    kitLabel: "FSR Fingertip Pucks",
    stepId: "puck-7",
    stepLabel: "Step 7 (Opt. Retrofit)",
    material: "TPU",
    profile: "TPU 85A–95A",
    priority: "OPTIONAL",
    plate: "TPU",
    plateLabel: "TPU Batch",
    dims: "9.0 × 9.0 × 3.5 mm",
    mass: "0.18 g",
    qty: "4 (optional)",
    figure: "puck_cross_section_and_print.webp",
    cue: "Tiny 9.0 mm soft TPU button dome: smooth crowned berry pad on top, recessed Ø7.90 mm outer skirt ring with one 4.8 mm tail notch on the underside, and a raised flat Ø4.40 mm center island boss surrounded by an air moat.",
  },
  {
    file: "fsr400b_backing_shim.step",
    name: "Contoured PETG FSR400B Backing Shim",
    kit: "puck",
    kitLabel: "FSR Fingertip Pucks",
    stepId: "puck-1",
    stepLabel: "Step 1 (All 4 Fingers)",
    material: "PETG",
    profile: "PETG 3-wall (P1)",
    priority: "CORE",
    plate: "1",
    plateLabel: "Plate 1",
    dims: "8.4 × 8.4 × 1.3 mm",
    mass: "0.06 g",
    qty: "6 (4 + 2 spares)",
    figure: "puck_cross_section_and_print.webp",
    cue: "Tiny rigid PETG coin wafer (Ø8.4 mm, only 1.3 mm edge / 0.42 mm center thick!) printed alongside the fit gauge on Plate 1. One side is DEAD-FLAT (for FSR400B); the opposite side has a subtle saddle curve matching Distal_Shell.",
  },
  {
    file: "fsr400b_silicone_mold.step",
    name: "2-Cavity Silicone Puck Casting Mold (Part C)",
    kit: "puck",
    kitLabel: "FSR Fingertip Pucks",
    stepId: "puck-8",
    stepLabel: "Step 8 (Opt. Cast)",
    material: "PETG",
    profile: "PETG 3-wall",
    priority: "OPTIONAL",
    plate: "5",
    plateLabel: "Plate 5",
    dims: "46.0 × 50.0 × 9.2 mm",
    mass: "9.4 g",
    qty: "1 (2 solids: base+lid)",
    figure: "puck_cross_section_and_print.webp",
    cue: "Two matching 46 × 22 mm rectangular PETG blocks side-by-side: Base half has 2 spherical Ø9.0 mm dome cavities with ring overflow moats & 2 diagonal dowel sockets; Lid half has 2 raised core plugs, Ø1.40 mm vent pinholes & 2 diagonal Ø4.0 mm dowel pins.",
  },

  // ---- HYPERBOLOID CAM ARM (8 parts — K2 Plus Plate 6) ----
  {
    file: "cam_arm_rod_fit_gauge.step",
    name: "Hyperboloid Ø2.5 mm CF Rod & M3 Nut Fit Gauge",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-1",
    stepLabel: "Step 1 (Print First!)",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "PRINT FIRST",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "74.0 × 20.0 × 5.0 mm",
    mass: "6.5 g",
    qty: "1",
    figure: "hyper_arm_print_layout.webp",
    cue: "Compact flat 74 × 20 × 5 mm test strip (much smaller than the 116 mm Ø14 mast gauge!) labeled '+05  +15  +25  +35  M3' with 4 tiny Ø2.55–2.85 mm carbon-rod test bores and 1 top-open DIN 934 M3 hex nut trap. Print first (~8 min on K2 Plus)!",
  },
  {
    file: "cam_arm_base.step",
    name: "2-DOF Gimbal Pan Base (S2000ML + Ø54 mm Collar)",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-2",
    stepLabel: "Steps 2 & 6",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "CORE",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "76.5 × 68.0 × 49.5 mm",
    mass: "65.1 g",
    qty: "1",
    figure: "hyper_arm_exploded_base.webp",
    cue: "Heaviest Plate 6 part: 68 × 68 mm square mounting flange (44 × 44 mm M4 hole square), tall open-top Ø54.0 mm concentric thrust collar on top, rectangular 40.8 × 20.4 mm S2000ML Pan Servo pocket inside, 4 side-entry gabled M3 nut traps, and a rear 48°-gabled JR-plug wire tunnel.",
  },
  {
    file: "cam_arm_turret.step",
    name: "Pan Turntable & Dual-Supported Pitch Yoke",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-3",
    stepLabel: "Steps 3–4",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "CORE",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "65.7 × 73.6 × 61.5 mm",
    mass: "33.4 g",
    qty: "1",
    figure: "hyper_arm_exploded_base.webp",
    cue: "Asymmetric U-shaped pitch yoke rising from a Ø49.4 mm round turntable base (underside recessed 25T disc + cross-horn pocket): tall open-top +Y forked ear with 4× M3 nut traps for horizontal Pitch Servo #2 opposite a rounded -Y coaxial M4 passive pivot ear.",
  },
  {
    file: "cam_arm_hyper_root.step",
    name: "Hyperboloid 3-Rod Root Hub (Dual-Supported Pitch Hub)",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-4",
    stepLabel: "Steps 4–5",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "CORE",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "66.6 × 77.0 × 58.0 mm",
    mass: "50.5 g",
    qty: "1",
    figure: "hyper_arm_exploded_base.webp",
    cue: "Sculpted 3-eared triangular crown atop a 48 mm-wide rectangular pitch drum: 3 upper split M3 pinch ears (18 mm deep tilted Ø2.70 mm bores at R = 28.0 mm), central Ø12 mm cable bore, recessed +Y 25T disc/X-cross pocket, -Y coaxial Ø4.35 mm M4 bore + internal nut trap, and bottom access bay.",
  },
  {
    file: "cam_arm_hyper_ring_1.step",
    name: "Hyperboloid Spacer Ring 1 (25% Span · Wide)",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-5",
    stepLabel: "Step 5",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "CORE",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "47.0 × 47.1 × 8.0 mm",
    mass: "7.4 g",
    qty: "1",
    figure: "hyper_arm_lattice_closeup.webp",
    cue: "WIDEST of the 3 skeletonized 8 mm-thick 3-spoke rings with central Ø8.6 mm snap-in cable loop and 3 zip-tie flexure rod bosses. DISTINGUISHING CUE: Outer index tab marked '1' (must face UP toward tip!) and widest rod circle R = 18.38 mm (47.0 mm across).",
  },
  {
    file: "cam_arm_hyper_ring_2.step",
    name: "Hyperboloid Spacer Ring 2 (50% Span · Waist)",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-5",
    stepLabel: "Step 5",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "CORE",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "43.2 × 37.1 × 8.0 mm",
    mass: "5.6 g",
    qty: "1",
    figure: "hyper_arm_lattice_closeup.webp",
    cue: "Compact 8 mm-thick 3-spoke waist ring with central snap-in cable loop and 3 zip-tie flexure rod bosses. DISTINGUISHING CUE: Outer index tab marked '2' (faces UP toward tip!) and TIGHTEST rod-hole circle R = 12.46 mm (sits near the r_min = 11.61 mm hourglass waist).",
  },
  {
    file: "cam_arm_hyper_ring_3.step",
    name: "Hyperboloid Spacer Ring 3 (75% Span · Flare)",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-5",
    stepLabel: "Step 5",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "CORE",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "40.4 × 36.2 × 8.0 mm",
    mass: "5.7 g",
    qty: "1",
    figure: "hyper_arm_lattice_closeup.webp",
    cue: "Compact 8 mm-thick 3-spoke upper ring that looks close to Ring 2 at a glance! DISTINGUISHING CUE: Outer index tab marked '3' (faces UP toward tip!), rod-hole circle R = 12.73 mm (40.4 × 36.2 mm) with bores tilted OUTWARD flaring toward the tip head.",
  },
  {
    file: "cam_arm_hyper_tip.step",
    name: "Hyperboloid Universal Tip Camera Head + ESP32-CAM Cradle",
    kit: "cam_arm",
    kitLabel: "Hyperboloid Cam Arm",
    stepId: "cam-6",
    stepLabel: "Steps 5–6",
    material: "PETG",
    profile: "PETG 4-wall (P6)",
    priority: "CORE",
    plate: "6",
    plateLabel: "Plate 6",
    dims: "57.0 × 50.0 × 43.0 mm",
    mass: "24.8 g",
    qty: "1",
    figure: "hyper_arm_lattice_closeup.webp",
    cue: "52.5 × 50.0 mm flat camera deck (central 1/4\"-20 oval slot + 4× M2 holes on 27 mm square) with an open Ø31 mm thumbscrew bay ringed by 3 tilted Ø2.70 mm flexure rod sockets (16 mm deep, R = 20.0 mm) and a 43 mm tall front clip-on ESP32-CAM cradle with 2 zip-tie slots.",
  },
];

const PLATE_SHEETS = [
  {
    file: "k2plus_7plates_contact_sheet.webp",
    title: "Creality K2 Plus — Plates 1–5 Contact Sheet (7 PETG Plates)",
    desc: "Decoded 300×300 G-code bed thumbnails for Plates 1, 2a, 2b, 3, 4a, 4b, and 5 (20 PETG .step parts, 240/70/35°C, Supports OFF, 0 overlaps).",
  },
  {
    file: "k2plus_7plates_bed_toolpaths.webp",
    title: "Creality K2 Plus — Plates 1–5 Extrusion Toolpaths & Footprints",
    desc: "Actual 350×350 mm bed XY extrusion bounds & EXCLUDE_OBJECT piece footprints showing exact layout of every part on Plates 1–5.",
  },
  {
    file: "hyper_arm_print_layout.webp",
    title: "Creality K2 Plus — Plate 6 Hyperboloid Cam Arm (8/8 Parts)",
    desc: "Single-plate CR-PETG layout (183.95 g, 6h 1m 52s, 307 layers, 0 supports, ZMin = 0.000 mm) covering all 8 cam_arm_* .step parts with >68 mm bed margin.",
  },
];

// ============================================================================
// MAIN ASSEMBLY GUIDE CONTROLLER
// ============================================================================

export class AssemblyGuideView {
  constructor({ liveOpsEl, assemblyEl, tabOpsEl, tabAssemblyEl, plotsEl = null, tabPlotsEl = null, onViewChanged = null }) {
    this.liveOpsEl = liveOpsEl;
    this.assemblyEl = assemblyEl;
    this.tabOpsEl = tabOpsEl;
    this.tabAssemblyEl = tabAssemblyEl;
    // Optional third top-level view (PLOTS, hash "#plots"); its content is owned by the caller.
    this.plotsEl = plotsEl;
    this.tabPlotsEl = tabPlotsEl;
    this.onViewChanged = onViewChanged;

    this.activeView = "ops";
    this.activeKit = "cage";
    this.mounted = false;

    // Part Identifier filter state
    this.partSearch = "";
    this.partKitFilter = "all";
    this.partPlateFilter = "all";
    this.partMatFilter = "all";
    this.partViewMode = "cards"; // "cards" | "table"

    // Reset button 2-step confirmation arming
    this.resetArmed = false;
    this.resetTimer = null;

    // Lightbox gallery state
    this.lightboxOpen = false;
    this.lightboxItems = [];
    this.lightboxIndex = 0;
    this.lightboxZoomed = false;
    this.lightboxEl = null;

    this.checks = this.loadChecks();
    this.allStepIds = KITS.flatMap((kit) => kit.steps.map((s) => s.id));

    this._onHashChange = () => this.syncFromHash();
    this._onCaptureKeyDown = (ev) => this.handleCaptureKeyDown(ev);
  }

  init() {
    this.tabOpsEl?.addEventListener("click", () => this.setView("ops", true));
    this.tabAssemblyEl?.addEventListener("click", () => this.setView("assembly", true));
    this.tabPlotsEl?.addEventListener("click", () => this.setView("plots", true));
    window.addEventListener("hashchange", this._onHashChange);
    // Capture-phase keydown handler so Escape closes the lightbox BEFORE SafetyBar sees it!
    window.addEventListener("keydown", this._onCaptureKeyDown, { capture: true });

    this.syncFromHash();
  }

  dispose() {
    window.removeEventListener("hashchange", this._onHashChange);
    window.removeEventListener("keydown", this._onCaptureKeyDown, { capture: true });
    if (this.resetTimer) {
      window.clearTimeout(this.resetTimer);
      this.resetTimer = null;
    }
    this.lightboxEl?.remove();
    this.lightboxEl = null;
  }

  loadChecks() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  }

  saveChecks() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(this.checks));
    } catch {
      // Ignore private-browsing / quota storage errors cleanly.
    }
  }

  syncFromHash() {
    const hash = (window.location.hash || "").toLowerCase();
    if (hash === "#assembly" || hash.startsWith("#assembly/")) {
      const sub = hash.startsWith("#assembly/") ? hash.slice("#assembly/".length) : "";
      if (sub && (sub === "parts" || KITS.some((k) => k.id === sub))) {
        this.activeKit = sub;
      }
      this.setView("assembly", false);
    } else if (this.plotsEl && (hash === "#plots" || hash.startsWith("#plots/"))) {
      this.setView("plots", false);
    } else {
      this.setView("ops", false);
    }
  }

  updateHash() {
    const target =
      this.activeView === "assembly"
        ? this.activeKit === "cage"
          ? "#assembly"
          : `#assembly/${this.activeKit}`
        : this.activeView === "plots"
          ? "#plots"
          : "";
    try {
      if (target) {
        if (window.location.hash !== target) {
          window.history.replaceState(null, "", target);
        }
      } else if (window.location.hash.startsWith("#assembly") || window.location.hash.startsWith("#plots")) {
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
      }
    } catch {
      // Fallback if replaceState is restricted.
    }
  }

  setView(view, shouldUpdateHash) {
    const previousView = this.activeView;
    this.activeView = view === "assembly" ? "assembly" : view === "plots" && this.plotsEl ? "plots" : "ops";
    const isAssembly = this.activeView === "assembly";
    const isPlots = this.activeView === "plots";
    const isOps = this.activeView === "ops";

    this.tabOpsEl?.classList.toggle("active", isOps);
    this.tabOpsEl?.setAttribute("aria-selected", String(isOps));
    this.tabAssemblyEl?.classList.toggle("active", isAssembly);
    this.tabAssemblyEl?.setAttribute("aria-selected", String(isAssembly));
    this.tabPlotsEl?.classList.toggle("active", isPlots);
    this.tabPlotsEl?.setAttribute("aria-selected", String(isPlots));

    this.liveOpsEl?.classList.toggle("hidden", !isOps);
    this.assemblyEl?.classList.toggle("hidden", !isAssembly);
    this.plotsEl?.classList.toggle("hidden", !isPlots);

    if (isAssembly) {
      if (!this.mounted) {
        this.mountShell();
        this.mounted = true;
      }
      this.renderKitNav();
      this.renderActiveTab();
      this.updateProgressUI();
    } else if (this.lightboxOpen) {
      this.closeLightbox();
    }

    if (shouldUpdateHash) {
      this.updateHash();
    }
    if (this.onViewChanged && previousView !== this.activeView) {
      this.onViewChanged(this.activeView);
    }
  }

  setActiveKit(kitId, highlightStepId = null) {
    this.activeKit = kitId;
    this.clearResetArm();
    this.renderKitNav();
    this.renderActiveTab();
    this.updateProgressUI();
    this.updateHash();

    if (highlightStepId) {
      window.requestAnimationFrame(() => {
        const el = this.assemblyEl.querySelector(`[data-step-id="${highlightStepId}"]`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
          el.classList.remove("highlight-pulse");
          void el.offsetWidth;
          el.classList.add("highlight-pulse");
        }
      });
    }
  }

  // ---------- Shell & Lightbox Mounting (Lazy on first Assembly Guide open) ----------
  mountShell() {
    this.assemblyEl.innerHTML = `
      <section class="ag-top-banner" aria-label="Assembly guide header and build progress">
        <div class="ag-hero-left">
          <div class="ag-eyebrow mono">
            <span class="panel-dot dot-cyan"></span>
            OFFLINE MECHANICAL REFERENCE · ${PARTS_CATALOG.length} / ${PARTS_CATALOG.length} VERIFIED NATIVE .STEP PARTS
          </div>
          <h1 class="ag-title">3D-Printed Parts &amp; Mechanical Assembly Guide</h1>
          <p class="ag-subtitle">
            Ground-truth dimensions, carbon-tube cut lists, orientation tips, and visual part identification directly from
            <code>hardware/mechanical/</code> — click any render or exploded diagram to zoom in close.
          </p>
        </div>
        <div class="ag-progress-box">
          <div class="ag-progress-head">
            <span class="ag-progress-label mono">OVERALL BUILD CHECKLIST</span>
            <span id="ag-total-count" class="ag-progress-count mono">0 / ${this.allStepIds.length} steps</span>
          </div>
          <div class="ag-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="${this.allStepIds.length}" aria-valuenow="0" id="ag-total-bar-wrap">
            <div id="ag-total-bar-fill" class="ag-progress-fill"></div>
          </div>
          <div class="ag-progress-foot">
            <span id="ag-kit-progress-text" class="mono">Current kit: 0 / 0</span>
            <button id="ag-btn-reset" type="button" class="btn btn-ghost btn-xs mono">Reset Checklist</button>
          </div>
        </div>
      </section>

      <nav id="ag-kit-nav" class="ag-kit-nav" role="tablist" aria-label="Assembly guide kits"></nav>
      <div id="ag-kit-content"></div>
    `;

    this.elTotalCount = this.assemblyEl.querySelector("#ag-total-count");
    this.elTotalBarWrap = this.assemblyEl.querySelector("#ag-total-bar-wrap");
    this.elTotalBarFill = this.assemblyEl.querySelector("#ag-total-bar-fill");
    this.elKitProgressText = this.assemblyEl.querySelector("#ag-kit-progress-text");
    this.elBtnReset = this.assemblyEl.querySelector("#ag-btn-reset");
    this.elKitNav = this.assemblyEl.querySelector("#ag-kit-nav");
    this.elKitContent = this.assemblyEl.querySelector("#ag-kit-content");

    this.elBtnReset.addEventListener("click", () => this.handleResetClick());
    this.mountLightbox();
  }

  mountLightbox() {
    if (this.lightboxEl) return;
    const el = document.createElement("div");
    el.id = "ag-lightbox";
    el.className = "ag-lightbox hidden";
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-label", "Zoomed assembly diagram viewer");
    el.innerHTML = `
      <div class="ag-lightbox-dialog">
        <div class="ag-lightbox-bar">
          <div class="ag-lightbox-title-wrap">
            <span id="ag-lb-counter" class="pill pill-cyan mono">1 / 1</span>
            <span id="ag-lb-title" class="ag-lightbox-title">Diagram</span>
          </div>
          <div class="panel-controls">
            <button id="ag-lb-zoom" type="button" class="btn btn-ghost btn-xs mono">100% ZOOM</button>
            <button id="ag-lb-close" type="button" class="btn btn-ghost btn-xs mono" aria-label="Close diagram">ESC ✕</button>
          </div>
        </div>
        <div id="ag-lb-stage" class="ag-lightbox-stage">
          <button id="ag-lb-prev" type="button" class="ag-lightbox-nav prev" aria-label="Previous diagram">‹</button>
          <img id="ag-lb-img" class="ag-lightbox-img" alt="">
          <button id="ag-lb-next" type="button" class="ag-lightbox-nav next" aria-label="Next diagram">›</button>
        </div>
        <div class="ag-lightbox-foot">
          <span id="ag-lb-desc"></span>
          <span class="ag-lightbox-keys">Click image to toggle 1:1 zoom · ← / → switch · Esc close</span>
        </div>
      </div>
    `;
    document.body.appendChild(el);
    this.lightboxEl = el;

    this.elLbCounter = el.querySelector("#ag-lb-counter");
    this.elLbTitle = el.querySelector("#ag-lb-title");
    this.elLbDesc = el.querySelector("#ag-lb-desc");
    this.elLbImg = el.querySelector("#ag-lb-img");
    this.elLbPrev = el.querySelector("#ag-lb-prev");
    this.elLbNext = el.querySelector("#ag-lb-next");
    this.elLbZoom = el.querySelector("#ag-lb-zoom");
    this.elLbClose = el.querySelector("#ag-lb-close");

    el.addEventListener("click", (ev) => {
      if (ev.target === el) this.closeLightbox();
    });
    this.elLbClose.addEventListener("click", () => this.closeLightbox());
    this.elLbPrev.addEventListener("click", () => this.stepLightbox(-1));
    this.elLbNext.addEventListener("click", () => this.stepLightbox(1));
    this.elLbZoom.addEventListener("click", () => this.toggleLightboxZoom());
    this.elLbImg.addEventListener("click", () => this.toggleLightboxZoom());
  }

  openLightbox(items, startIndex = 0) {
    if (!items || items.length === 0) return;
    this.lightboxItems = items;
    this.lightboxIndex = Math.max(0, Math.min(startIndex, items.length - 1));
    this.lightboxZoomed = false;
    this.lightboxOpen = true;
    this.renderLightboxItem();
    this.lightboxEl.classList.remove("hidden");
  }

  closeLightbox() {
    this.lightboxOpen = false;
    this.lightboxEl?.classList.add("hidden");
  }

  stepLightbox(delta) {
    if (!this.lightboxOpen || this.lightboxItems.length <= 1) return;
    const len = this.lightboxItems.length;
    this.lightboxIndex = (this.lightboxIndex + delta + len) % len;
    this.lightboxZoomed = false;
    this.renderLightboxItem();
  }

  toggleLightboxZoom() {
    this.lightboxZoomed = !this.lightboxZoomed;
    this.elLbImg.classList.toggle("zoomed", this.lightboxZoomed);
    this.elLbZoom.textContent = this.lightboxZoomed ? "FIT SCREEN" : "100% ZOOM";
  }

  renderLightboxItem() {
    const item = this.lightboxItems[this.lightboxIndex];
    if (!item) return;
    this.elLbCounter.textContent = `${this.lightboxIndex + 1} / ${this.lightboxItems.length}`;
    this.elLbTitle.textContent = item.title;
    this.elLbDesc.textContent = item.desc || "";
    this.elLbImg.src = imgUrl(item.file);
    this.elLbImg.alt = item.title;
    this.elLbImg.classList.toggle("zoomed", this.lightboxZoomed);
    this.elLbZoom.textContent = this.lightboxZoomed ? "FIT SCREEN" : "100% ZOOM";

    const multi = this.lightboxItems.length > 1;
    this.elLbPrev.classList.toggle("hidden", !multi);
    this.elLbNext.classList.toggle("hidden", !multi);
  }

  handleCaptureKeyDown(ev) {
    if (!this.lightboxOpen) return;
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      ev.stopPropagation();
      this.closeLightbox();
    } else if (ev.key === "ArrowLeft") {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      this.stepLightbox(-1);
    } else if (ev.key === "ArrowRight") {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      this.stepLightbox(1);
    }
  }

  // ---------- Progress & Reset Handling ----------
  getKitCounts(kit) {
    const total = kit.steps.length;
    const done = kit.steps.reduce((acc, s) => acc + (this.checks[s.id] ? 1 : 0), 0);
    return { done, total };
  }

  updateProgressUI() {
    if (!this.mounted) return;
    const total = this.allStepIds.length;
    const done = this.allStepIds.reduce((acc, id) => acc + (this.checks[id] ? 1 : 0), 0);
    const pct = total > 0 ? Math.round((done / total) * 100) : 0;

    this.elTotalCount.textContent = `${done} / ${total} steps (${pct}%)`;
    this.elTotalBarFill.style.width = `${pct}%`;
    this.elTotalBarWrap.setAttribute("aria-valuenow", String(done));

    const currentKit = KITS.find((k) => k.id === this.activeKit);
    if (currentKit) {
      const kc = this.getKitCounts(currentKit);
      this.elKitProgressText.textContent = `${currentKit.shortTitle}: ${kc.done} / ${kc.total} done`;
      this.elBtnReset.classList.remove("hidden");
    } else {
      this.elKitProgressText.textContent = `All ${PARTS_CATALOG.length} printed parts indexed`;
      this.elBtnReset.classList.toggle("hidden", done === 0);
    }

    // Update badge counts in sub-tab bar
    for (const kit of KITS) {
      const badge = this.elKitNav.querySelector(`[data-kit-badge="${kit.id}"]`);
      if (!badge) continue;
      const kc = this.getKitCounts(kit);
      badge.textContent = `${kc.done}/${kc.total}`;
      badge.classList.toggle("complete", kc.done === kc.total && kc.total > 0);
    }
  }

  clearResetArm() {
    this.resetArmed = false;
    if (this.resetTimer) {
      window.clearTimeout(this.resetTimer);
      this.resetTimer = null;
    }
    if (this.elBtnReset) {
      this.elBtnReset.textContent = "Reset Checklist";
      this.elBtnReset.classList.remove("btn-danger-soft");
      this.elBtnReset.classList.add("btn-ghost");
    }
  }

  handleResetClick() {
    if (!this.resetArmed) {
      this.resetArmed = true;
      const currentKit = KITS.find((k) => k.id === this.activeKit);
      this.elBtnReset.textContent = currentKit ? `Confirm Reset (${currentKit.shortTitle})?` : "Confirm Reset All?";
      this.elBtnReset.classList.remove("btn-ghost");
      this.elBtnReset.classList.add("btn-danger-soft");
      this.resetTimer = window.setTimeout(() => this.clearResetArm(), 4000);
      return;
    }

    const currentKit = KITS.find((k) => k.id === this.activeKit);
    if (currentKit) {
      for (const s of currentKit.steps) {
        delete this.checks[s.id];
      }
    } else {
      this.checks = {};
    }
    this.saveChecks();
    this.clearResetArm();
    this.renderActiveTab();
    this.updateProgressUI();
  }

  // ---------- Kit Navigation Bar ----------
  renderKitNav() {
    const kitButtons = KITS.map((kit) => {
      const kc = this.getKitCounts(kit);
      const active = this.activeKit === kit.id;
      return `
        <button
          type="button"
          role="tab"
          class="ag-kit-tab ${active ? "active" : ""}"
          data-kit-tab="${kit.id}"
          aria-selected="${active}"
        >
          <span class="ag-kit-num">${kit.num}</span>
          <span>${esc(kit.shortTitle)}</span>
          <span class="ag-kit-badge ${kc.done === kc.total && kc.total > 0 ? "complete" : ""}" data-kit-badge="${kit.id}">${kc.done}/${kc.total}</span>
        </button>
      `;
    }).join("");

    const partsActive = this.activeKit === "parts";
    this.elKitNav.innerHTML = `
      ${kitButtons}
      <button
        type="button"
        role="tab"
        class="ag-kit-tab ${partsActive ? "active" : ""}"
        data-kit-tab="parts"
        aria-selected="${partsActive}"
      >
        <span class="ag-kit-num">${KITS.length + 1}</span>
        <span>Part Identifier ("Which part is in my hand?")</span>
        <span class="ag-kit-badge">${PARTS_CATALOG.length} parts</span>
      </button>
    `;

    this.elKitNav.querySelectorAll("[data-kit-tab]").forEach((btn) => {
      btn.addEventListener("click", () => this.setActiveKit(btn.dataset.kitTab));
    });
  }

  // ---------- Render Active Sub-Tab ----------
  renderActiveTab() {
    if (this.activeKit === "parts") {
      this.renderPartsIdentifierTab();
      return;
    }
    const kit = KITS.find((k) => k.id === this.activeKit) || KITS[0];
    this.renderKitDetail(kit);
  }

  renderKitDetail(kit) {
    const galleryItems = kit.gallery;
    const isTwoCol = galleryItems.length === 2;

    const specsHtml = kit.specs
      .map(
        (sp) => `
          <div class="ag-spec-card">
            <span class="ag-spec-k mono">${esc(sp.k)}</span>
            <span class="ag-spec-v mono">${esc(sp.v)}</span>
            <span class="ag-spec-note">${esc(sp.note)}</span>
          </div>
        `
      )
      .join("");

    const galleryHtml = galleryItems
      .map(
        (item, idx) => `
          <button type="button" class="ag-figure-btn" data-gallery-idx="${idx}" aria-label="Zoom ${esc(item.title)}">
            <div class="ag-figure-stage ${isTwoCol ? "wide contain" : ""}">
              <img src="${imgUrl(item.file)}" alt="${esc(item.title)}" loading="lazy" decoding="async">
              <span class="ag-zoom-badge">ZOOM ⤢</span>
            </div>
            <div class="ag-figure-caption">
              <span class="ag-figure-title">${esc(item.title)}</span>
              <span class="ag-figure-desc">${esc(item.desc)}</span>
            </div>
          </button>
        `
      )
      .join("");

    const refTablesHtml = kit.refTables
      .map(
        (tbl) => `
          <section class="panel">
            <div class="panel-header">
              <div class="panel-title-group">
                <span class="panel-dot dot-cyan"></span>
                <h2 class="panel-title">${esc(tbl.title)}</h2>
              </div>
            </div>
            <div class="ag-table-wrap">
              <table class="ag-table">
                <thead>
                  <tr>${tbl.headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr>
                </thead>
                <tbody>
                  ${tbl.rows
                    .map(
                      (r) => `
                        <tr class="${r.cls || ""}">
                          ${r.cells.map((c) => `<td>${c}</td>`).join("")}
                        </tr>
                      `
                    )
                    .join("")}
                </tbody>
              </table>
            </div>
          </section>
        `
      )
      .join("");

    const stepsHtml = kit.steps
      .map((step, idx) => {
        const checked = Boolean(this.checks[step.id]);
        const partPills = (step.parts || [])
          .map((p) => {
            const isTpu = p.toLowerCase().includes("tpu");
            return `<span class="ag-part-pill ${isTpu ? "ag-tpu-pill" : ""}">3D · ${esc(p)}</span>`;
          })
          .join("");
        const hwPills = (step.hardware || [])
          .map((h) => `<span class="ag-hw-pill">HW · ${esc(h)}</span>`)
          .join("");

        return `
          <article class="ag-step-card ${checked ? "checked" : ""}" data-step-id="${step.id}">
            <div class="ag-step-top">
              <label class="ag-step-check-label">
                <input
                  type="checkbox"
                  class="ag-step-checkbox"
                  data-check-step="${step.id}"
                  ${checked ? "checked" : ""}
                >
                <span class="ag-step-heading">
                  <span class="ag-step-num">STEP ${idx + 1}</span>
                  <span class="ag-step-title">${esc(step.title)}</span>
                </span>
              </label>
              ${
                step.figure
                  ? `<button type="button" class="ag-step-thumb-btn" data-open-figure="${esc(step.figure)}">VIEW DIAGRAM ⤢</button>`
                  : ""
              }
            </div>
            <div class="ag-step-body">
              <p class="ag-step-text">${esc(step.text)}</p>
              ${
                partPills || hwPills
                  ? `<div class="ag-pill-row">${partPills}${hwPills}</div>`
                  : ""
              }
              ${
                step.watchout
                  ? `
                    <div class="ag-watchout ${step.danger ? "danger" : ""}">
                      <span class="ag-watchout-tag">${step.danger ? "SAFETY / LIMIT" : "WATCH OUT / ORIENTATION"}</span>
                      <span>${esc(step.watchout)}</span>
                    </div>
                  `
                  : ""
              }
            </div>
          </article>
        `;
      })
      .join("");

    this.elKitContent.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:14px;">
        <section class="panel">
          <div class="panel-header">
            <div class="panel-title-group">
              <span class="panel-dot dot-cyan"></span>
              <h2 class="panel-title">${esc(kit.title)}</h2>
              <span class="pill pill-cyan mono">${esc(kit.platesBadge)}</span>
            </div>
            <button type="button" class="btn btn-ghost btn-xs mono" id="ag-btn-jump-parts">Identify Printed Parts →</button>
          </div>
          <p class="ag-subtitle" style="max-width:none;">${esc(kit.subtitle)}</p>
          <div class="ag-spec-grid">${specsHtml}</div>
        </section>

        <section class="panel">
          <div class="panel-header">
            <div class="panel-title-group">
              <span class="panel-dot dot-ok"></span>
              <h2 class="panel-title">CAD RENDERS &amp; EXPLODED VIEWS (CLICK ANY IMAGE TO ZOOM)</h2>
            </div>
            <span class="meta-readout mono">${galleryItems.length} HIGH-RES DIAGRAMS</span>
          </div>
          <div class="ag-gallery-grid ${isTwoCol ? "two-col" : ""}">${galleryHtml}</div>
        </section>

        <section class="panel">
          <div class="panel-header ag-steps-header">
            <div class="panel-title-group">
              <span class="panel-dot dot-warn"></span>
              <h2 class="panel-title">STEP-BY-STEP PHYSICAL ASSEMBLY CHECKLIST</h2>
              <span class="pill pill-neutral mono">${kit.steps.length} STEPS · AUTO-SAVED LOCALLY</span>
            </div>
          </div>
          <div class="ag-steps-list">${stepsHtml}</div>
        </section>

        <div class="ag-ref-grid">${refTablesHtml}</div>
      </div>
    `;

    // Bind gallery zoom buttons
    this.elKitContent.querySelectorAll("[data-gallery-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number.parseInt(btn.dataset.galleryIdx, 10) || 0;
        this.openLightbox(galleryItems, idx);
      });
    });

    // Bind per-step "VIEW DIAGRAM" buttons
    const allKitFigures = [...galleryItems];
    for (const k of KITS) {
      for (const g of k.gallery) {
        if (!allKitFigures.some((x) => x.file === g.file)) allKitFigures.push(g);
      }
    }
    this.elKitContent.querySelectorAll("[data-open-figure]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const file = btn.dataset.openFigure;
        const idx = allKitFigures.findIndex((g) => g.file === file);
        if (idx >= 0) {
          this.openLightbox(allKitFigures, idx);
        }
      });
    });

    // Bind checklist checkboxes
    this.elKitContent.querySelectorAll("[data-check-step]").forEach((cb) => {
      cb.addEventListener("change", () => {
        const stepId = cb.dataset.checkStep;
        if (cb.checked) {
          this.checks[stepId] = true;
        } else {
          delete this.checks[stepId];
        }
        this.saveChecks();
        const card = cb.closest(".ag-step-card");
        card?.classList.toggle("checked", cb.checked);
        this.updateProgressUI();
      });
    });

    // Bind quick jump to Part Identifier
    this.elKitContent.querySelector("#ag-btn-jump-parts")?.addEventListener("click", () => {
      this.partKitFilter = kit.id;
      this.setActiveKit("parts");
    });
  }

  // ---------- Tab 6: Part Identifier ("Which part is in my hand?") ----------
  renderPartsIdentifierTab() {
    const sheetsHtml = PLATE_SHEETS.map(
      (item, idx) => `
        <button type="button" class="ag-figure-btn" data-plate-sheet-idx="${idx}" aria-label="Zoom ${esc(item.title)}">
          <div class="ag-figure-stage wide contain">
            <img src="${imgUrl(item.file)}" alt="${esc(item.title)}" loading="lazy" decoding="async">
            <span class="ag-zoom-badge">ZOOM ⤢</span>
          </div>
          <div class="ag-figure-caption">
            <span class="ag-figure-title">${esc(item.title)}</span>
            <span class="ag-figure-desc">${esc(item.desc)}</span>
          </div>
        </button>
      `
    ).join("");

    const lookalikesHtml = LOOKALIKE_GUIDES.map(
      (item) => `
        <div class="ag-lookalike-card">
          <div class="ag-lookalike-title">${esc(item.title)}</div>
          <div class="ag-lookalike-body">${item.body}</div>
        </div>
      `
    ).join("");

    this.elKitContent.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:14px;">
        <section class="panel">
          <div class="panel-header">
            <div class="panel-title-group">
              <span class="panel-dot dot-warn"></span>
              <h2 class="panel-title">QUICK LOOK-ALIKE DISAMBIGUATOR ("WHICH TWIN PART IS IN MY HAND?")</h2>
            </div>
            <span class="pill pill-warn mono">${LOOKALIKE_GUIDES.length} COMMON MIX-UPS SOLVED</span>
          </div>
          <div class="ag-lookalike-grid">${lookalikesHtml}</div>
        </section>

        <section class="panel">
          <div class="panel-header">
            <div class="panel-title-group">
              <span class="panel-dot dot-cyan"></span>
              <h2 class="panel-title">CREALITY K2 PLUS PRINT PLATE VISUAL REFERENCE SHEETS (28 PETG + 3 TPU = 31 PARTS)</h2>
            </div>
            <span class="meta-readout mono">CLICK TO INSPECT EVERY PLATE CLOSE-UP</span>
          </div>
          <div class="ag-gallery-grid">${sheetsHtml}</div>
        </section>

        <section class="panel">
          <div class="panel-header">
            <div class="panel-title-group">
              <span class="panel-dot dot-ok"></span>
              <h2 class="panel-title">ALL ${PARTS_CATALOG.length} PRINTED PARTS DIRECTORY</h2>
              <span id="ag-parts-count-pill" class="pill pill-cyan mono">${PARTS_CATALOG.length} / ${PARTS_CATALOG.length} SHOWN</span>
            </div>
            <div class="segmented" role="group" aria-label="Parts view mode">
              <button type="button" class="seg-btn ${this.partViewMode === "cards" ? "active" : ""}" data-parts-view="cards">CARDS</button>
              <button type="button" class="seg-btn ${this.partViewMode === "table" ? "active" : ""}" data-parts-view="table">TABLE</button>
            </div>
          </div>

          <div class="ag-filter-bar">
            <input
              id="ag-part-search"
              type="search"
              class="ag-search-input mono"
              placeholder="Search shape cue, filename, plate, mm size (e.g. 'hex', 'ring', 'plate 6', 'clevis', '224')..."
              value="${esc(this.partSearch)}"
              autocomplete="off"
              spellcheck="false"
            >
            <div class="ag-filter-group" id="ag-kit-filter-chips">
              ${[
                ["all", `All (${PARTS_CATALOG.length})`],
                ["cage", "Rover Cage (6)"],
                ["mast", "Camera Mast (8)"],
                ["saddle", "Hand Saddle (4)"],
                ["puck", "FSR Pucks (5)"],
                ["cam_arm", "Hyperboloid Cam Arm (8)"],
              ]
                .map(
                  ([val, lbl]) => `
                    <button type="button" class="ag-chip-btn ${this.partKitFilter === val ? "active" : ""}" data-filter-kit="${val}">${lbl}</button>
                  `
                )
                .join("")}
            </div>
            <div class="ag-filter-group">
              <select id="ag-plate-filter" class="ctrl-select mono" aria-label="Filter by print plate">
                <option value="all" ${this.partPlateFilter === "all" ? "selected" : ""}>All Plates</option>
                <option value="1" ${this.partPlateFilter === "1" ? "selected" : ""}>Plate 1 (Gauge &amp; 6× Shims)</option>
                <option value="2a" ${this.partPlateFilter === "2a" ? "selected" : ""}>Plate 2a (Orig Saddle + Cams)</option>
                <option value="2b" ${this.partPlateFilter === "2b" ? "selected" : ""}>Plate 2b (Enh Saddle + Cams)</option>
                <option value="3" ${this.partPlateFilter === "3" ? "selected" : ""}>Plate 3 (Camera Mast Kit)</option>
                <option value="4a" ${this.partPlateFilter === "4a" ? "selected" : ""}>Plate 4a (Cage Top &amp; Clamps)</option>
                <option value="4b" ${this.partPlateFilter === "4b" ? "selected" : ""}>Plate 4b (Cage Bottom Deck)</option>
                <option value="5" ${this.partPlateFilter === "5" ? "selected" : ""}>Plate 5 (Silicone Mold)</option>
                <option value="6" ${this.partPlateFilter === "6" ? "selected" : ""}>Plate 6 (Hyperboloid Cam Arm · 8 pcs)</option>
                <option value="TPU" ${this.partPlateFilter === "TPU" ? "selected" : ""}>TPU Batch (Sleeves &amp; Pucks)</option>
              </select>
              <select id="ag-mat-filter" class="ctrl-select mono" aria-label="Filter by filament material">
                <option value="all" ${this.partMatFilter === "all" ? "selected" : ""}>PETG + TPU</option>
                <option value="PETG" ${this.partMatFilter === "PETG" ? "selected" : ""}>PETG Only (28)</option>
                <option value="TPU" ${this.partMatFilter === "TPU" ? "selected" : ""}>TPU Only (3)</option>
              </select>
            </div>
          </div>

          <div id="ag-parts-results"></div>
        </section>
      </div>
    `;

    // Bind plate sheet lightbox
    this.elKitContent.querySelectorAll("[data-plate-sheet-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number.parseInt(btn.dataset.plateSheetIdx, 10) || 0;
        this.openLightbox(PLATE_SHEETS, idx);
      });
    });

    // Bind search & filter controls
    const elSearch = this.elKitContent.querySelector("#ag-part-search");
    const elPlate = this.elKitContent.querySelector("#ag-plate-filter");
    const elMat = this.elKitContent.querySelector("#ag-mat-filter");

    elSearch.addEventListener("input", () => {
      this.partSearch = elSearch.value;
      this.renderFilteredParts();
    });
    elPlate.addEventListener("change", () => {
      this.partPlateFilter = elPlate.value;
      this.renderFilteredParts();
    });
    elMat.addEventListener("change", () => {
      this.partMatFilter = elMat.value;
      this.renderFilteredParts();
    });
    this.elKitContent.querySelectorAll("[data-filter-kit]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.partKitFilter = btn.dataset.filterKit;
        this.elKitContent.querySelectorAll("[data-filter-kit]").forEach((b) => {
          b.classList.toggle("active", b.dataset.filterKit === this.partKitFilter);
        });
        this.renderFilteredParts();
      });
    });
    this.elKitContent.querySelectorAll("[data-parts-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.partViewMode = btn.dataset.partsView;
        this.elKitContent.querySelectorAll("[data-parts-view]").forEach((b) => {
          b.classList.toggle("active", b.dataset.partsView === this.partViewMode);
        });
        this.renderFilteredParts();
      });
    });

    this.renderFilteredParts();
  }

  getFilteredParts() {
    const q = this.partSearch.trim().toLowerCase();
    return PARTS_CATALOG.filter((p) => {
      if (this.partKitFilter !== "all" && p.kit !== this.partKitFilter) return false;
      if (this.partMatFilter !== "all" && p.material !== this.partMatFilter) return false;
      if (this.partPlateFilter !== "all") {
        // Camera brackets appear on both Plate 2a and 2b!
        const plateMatch =
          p.plate === this.partPlateFilter ||
          (p.plateLabel.includes("2a") && this.partPlateFilter === "2a") ||
          (p.plateLabel.includes("2b") && this.partPlateFilter === "2b");
        if (!plateMatch) return false;
      }
      if (!q) return true;
      const hay = `${p.file} ${p.name} ${p.cue} ${p.dims} ${p.plateLabel} ${p.kitLabel} ${p.material} ${p.priority} ${p.qty}`.toLowerCase();
      return hay.includes(q);
    });
  }

  renderFilteredParts() {
    const resultsEl = this.elKitContent.querySelector("#ag-parts-results");
    const countPill = this.elKitContent.querySelector("#ag-parts-count-pill");
    if (!resultsEl || !countPill) return;

    const list = this.getFilteredParts();
    countPill.textContent = `${list.length} / ${PARTS_CATALOG.length} SHOWN`;

    if (list.length === 0) {
      resultsEl.innerHTML = `
        <div class="ag-empty-filter">
          No printed parts match your current filter. Try clearing the search box or switching back to <strong>All Plates</strong>.
        </div>
      `;
      return;
    }

    const priorityClass = (prio) => {
      if (prio === "PRINT FIRST") return "pill-warn";
      if (prio === "CORE") return "pill-ok";
      if (prio === "PICK ONE") return "pill-cyan";
      return "pill-neutral";
    };

    if (this.partViewMode === "table") {
      resultsEl.innerHTML = `
        <div class="ag-table-wrap">
          <table class="ag-table">
            <thead>
              <tr>
                <th>Filename &amp; Part</th>
                <th>Plate / Mat</th>
                <th>Qty</th>
                <th>Size X×Y×Z (mm)</th>
                <th>Visual / Shape Cues</th>
                <th>Used In</th>
              </tr>
            </thead>
            <tbody>
              ${list
                .map(
                  (p) => `
                    <tr>
                      <td>
                        <strong>${esc(p.name)}</strong><br>
                        <span class="ag-code">${esc(p.file)}</span>
                      </td>
                      <td>
                        <span class="pill ${p.material === "TPU" ? "pill-warn" : "pill-neutral"} mono">${esc(p.plateLabel)}</span><br>
                        <span class="meta-readout mono">${esc(p.profile)}</span>
                      </td>
                      <td class="mono"><strong>${esc(p.qty)}</strong></td>
                      <td class="mono">${esc(p.dims)}<br><span class="meta-readout">${esc(p.mass)}</span></td>
                      <td>${esc(p.cue)}</td>
                      <td>
                        <button type="button" class="ag-jump-btn" data-jump-kit="${p.kit}" data-jump-step="${p.stepId}">
                          ${esc(p.kitLabel)} · ${esc(p.stepLabel)} →
                        </button>
                      </td>
                    </tr>
                  `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
    } else {
      resultsEl.innerHTML = `
        <div class="ag-parts-grid">
          ${list
            .map(
              (p) => `
                <article class="ag-part-card">
                  <div class="ag-part-card-head">
                    <div>
                      <div class="ag-part-name">${esc(p.name)}</div>
                      <div class="ag-part-file">${esc(p.file)}</div>
                    </div>
                    <span class="pill ${priorityClass(p.priority)} mono">${esc(p.priority)}</span>
                  </div>
                  <div class="ag-part-cue">
                    <strong>In Your Hand:</strong> ${esc(p.cue)}
                  </div>
                  <div class="ag-part-meta">
                    <div class="ag-part-kv">
                      <span class="ag-part-kv-k">Dimensions</span>
                      <span class="ag-part-kv-v">${esc(p.dims)}</span>
                    </div>
                    <div class="ag-part-kv">
                      <span class="ag-part-kv-k">Qty / Unit Mass</span>
                      <span class="ag-part-kv-v">${esc(p.qty)} · ${esc(p.mass)}</span>
                    </div>
                    <div class="ag-part-kv">
                      <span class="ag-part-kv-k">Plate &amp; Filament</span>
                      <span class="ag-part-kv-v">${esc(p.plateLabel)} · ${esc(p.material)}</span>
                    </div>
                  </div>
                  <div class="ag-part-card-foot">
                    <button type="button" class="ag-step-thumb-btn" data-part-figure="${esc(p.figure)}" data-part-title="${esc(p.name)} (${esc(p.file)})">
                      PREVIEW ⤢
                    </button>
                    <button type="button" class="ag-jump-btn" data-jump-kit="${p.kit}" data-jump-step="${p.stepId}">
                      ${esc(p.kitLabel)} · ${esc(p.stepLabel)} →
                    </button>
                  </div>
                </article>
              `
            )
            .join("")}
        </div>
      `;
    }

    // Bind jump-to-step buttons
    resultsEl.querySelectorAll("[data-jump-kit]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.setActiveKit(btn.dataset.jumpKit, btn.dataset.jumpStep);
      });
    });

    // Bind part preview lightbox buttons
    const allFigures = [...KITS.flatMap((k) => k.gallery), ...PLATE_SHEETS];
    resultsEl.querySelectorAll("[data-part-figure]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const file = btn.dataset.partFigure;
        const idx = allFigures.findIndex((f) => f.file === file);
        if (idx >= 0) {
          this.openLightbox(allFigures, idx);
        } else {
          this.openLightbox([{ file, title: btn.dataset.partTitle, desc: "" }], 0);
        }
      });
    });
  }
}
