// ============================================================================
// fold60 — 62-key folding PG1316S keyboard, OpenSCAD 2021.01.
// Dimensions are in mm. XY follows ergogen/config.yaml, with the hinge
// at x=0. Shells and internals use assembly Z. Covers use their underside
// as local z=0. The export modes below orient each part for printing.
// ============================================================================

MODE = "deployed";
// Use "pip" for the captive buttons co-printed with the TPU seal, or
// "hat" for a right cover that accepts separate hollow caps.
AUX_BTN_MODE = "pip";
$fn = 36;

// --- Core Stackup & Layout Dimensions (mm) ---
PITCH       = 17.0;
CAP_W       = 16.25;    // Worst-case real square Kailh 1U keycap (BSPG1316S-06003 16.00+/-0.15 mm; physical 16.05x16.25 mm)
CAP_R       = 0.25;     // Sharp square outer corner radius of real Kailh 1U PC keycaps
CAP_H       = 4.05;     // True Kailh PG1316S STEP assembled switch + keycap height above PCB (4.03 mm nominal)
PCB_T       = 1.0;      // 1.0 mm 2-layer FR-4 PCB (single-sided F.Cu PCBA)
FLOOR_T     = 1.1;      // Solid flat bottom floor under all 62 pure-SMD switches (0 B.Cu solder blobs!)
SLAB_H      = 7.0;      // 1.1 + 1.0 + 4.05 = 6.15 mm cap top -> +0.85 mm proud spine / +0.60 mm proud wrap-around cover (6.75 mm deck; 14.0 mm folded!)
COVER_T     = 1.25;     // Nominal cover recess depth below SLAB_H (wrap-around top cover sits at z = 5.75..6.75 mm -> exact 1.00 mm planar deck!)
ELEC_DY     = 4.0;      // Option B rear-bay / alpha +Y shift (mm)
HALF_W      = 150.5;    // Folded slab width (152.5 mm bbox over r=2.20 hinge knuckles; vs iClever BK06 158.0 mm)
HALF_D      = 113.0;    // Folded depth (+4.0 mm Option B alpha-to-thumb spacing)
SPLAY_DEG   = 13.0;     // Per-half ergonomic V-splay (26.0 deg total)

// Exact Ergogen origin & column stagger (matches ergogen/config.yaml 1:1 — Option B: -2.5 mm X, +4.0 mm Y)
HAND_OX     = -137.5;
HAND_OY     = 50.8;
STAGGER     = [0, 0, 6, 10, 6, 4]; // c0_outer -> c5_inner

// 7-key middle-clustered thumb keys on Left half: [abs_x, abs_y, rot_deg]
// 5 lower primary arc (t0 under c2 ring -> t4 beside hinge) + 2 upper inner (t5..t6 above t3..t4)
THUMBS_ABS_L = [
    [-89.8, 22.5, -14.0],
    [-72.0, 17.5, -11.0],
    [-53.5, 13.5,  -7.0],
    [-35.0, 11.0,  -2.0],
    [-17.0, 11.0,   0.0],
    [-32.2, 28.6,  -2.0],
    [-14.6, 28.6,   0.0]
];

// Concentric PCB polygon (Left half, x <= -4.5; tightened 2-segment convex front thumb arc
// (-45.25,2.5)->(-69.90,7.43)->(-115.11,20.78) meeting the intact SW diagonal chamfer; mirrors on Right)
PCB_PTS_L = [
    [   -4.5,    2.5 ],
    [  -45.25,   2.5 ],
    [  -69.90,   7.43],
    [ -115.11,  20.78],
    [ -147.75,  43.65],
    [ -136.0,  108.2 ],
    [ -132.0,  110.5 ],
    [   -4.5,  110.5 ]
];

// Electronics bay boundary (+4.0 mm Y Option B shift). The step at the spine leaves room for the FFC arch.
COVER_PTS_L = [
    [ -3.8,  55.0],
    [ -8.4,  55.0],
    [ -8.4,  42.0],
    [-35.0,  42.0],
    [-35.0,  66.0],
    [-29.0,  88.0],
    [-29.0,  92.5],
    [-30.2,  96.5],
    [-45.5,  97.8],
    [-46.8,  99.5],
    [-46.8, 111.2],
    [ -3.8, 111.2]
];

// --- Split-Pin Hinge Parameters (pin axis along x = 0, z = SLAB_H) ---
PIN_D       = 1.75;     // Two Ø1.75 mm standard 3D-printer filament pins (PETG/Nylon/PLA; Lower 35.2 mm + Upper 49.5 mm)
PIN_BORE_D  = 2.00;     // Horizontal 45-deg teardrop bore (passes 1.75+/-0.05 mm & Ø1.85 mm max filament smoothly w/ FDM shrinkage!)
KNUCKLE_R   = 2.20;     // 4.40 mm OD barrel (>= 0.91 mm min radial wall everywhere incl. teardrop apex & Ø2.56 outer flare!)
HINGE_CLR   = 0.25;     // Axial gap between alternating Left/Right knuckles

// 5 Left + 5 Right interleaving knuckle segments (leaving y = 41.0..57.0 = 16.0 mm pin-free FFC chamber!)
// Innermost knuckles (Right [31.8..41.0] & Left [57.0..66.0]) have 0.80 mm BLIND inner walls (bores stop @ 40.2 & 57.8)
// so filament pins can NEVER slide inward into the FFC chamber; outer entries open cleanly through y = -1 / HALF_D+1
// with Ø2.56->Ø2.00 x 1.0 mm conical flare countersinks (>= 0.91 mm outer wall) for flush heat-mushroom retention!
LEFT_KNUCKLES  = [ [4.0, 13.0], [22.5, 31.5], [57.0, 66.0], [75.0, 83.5], [92.5, 100.5] ];
RIGHT_KNUCKLES = [ [13.3, 22.2], [31.8, 41.0], [66.3, 74.7], [83.8, 92.2], [100.8, 108.5] ];

// --- FFC Channel Parameters (centered at y = 49.0 mm inside 16.0 mm pin-free zone!) ---
FFC_Y       = 49.0;
FFC_CH_W    = 10.4;     // 10.4 mm wide channel for 7.5 mm wide 14-pin 0.5 mm Type-A FFC
FFC_Z_BOT   = 1.2;      // Dropped smooth slack-channel floor (5.80 mm chamber height below SLAB_H=7.00 mm!)
FFC_X_C     = 11.80;    // FFC mouth reference (FFC_X_C - 2.825 = 8.975 mm closed mouth for AFC07-S14FCC-00 at x = +/-12.755 mm!)

// --- Closure Magnets (4x 4x2 mm N52 per half in solid perimeter bezel, clear of all 62 16.25 mm square keys!) ---
MAG_POS_L = [
    [-131.0,  34.0],
    [-106.5, 109.0],
    [-113.0,  21.4],
    [ -54.0, 108.5]
];

// PCB registration and heat-stake pin centers, mirrored on the right.
REG_PINS_L = [
    [-122.0,  30.0],
    [-116.0, 108.5],
    [-105.0,  28.5],
    [ -48.2, 104.8],
    [ -42.5,  24.5],
    [  -6.5,  16.5]
];

// --- Real STEP-Verified HRO TYPE-C-31-M-12 (LCSC C165948) Stadium Geometry ---
// Measured directly from EasyEDA/LCSC C165948 AP214 STEP (USB-C_SMD-TYPE-C-31-M-12.step, UUID 617b05f9bba7410b96c001093d8189e4)
// & HRO TYPE-C-31-M-12 mechanical drawing:
//   - Outer stainless barrel: 8.94 x 3.20 mm, corner radius r = 1.00 mm (inner 8.34 x 2.56 mm, r = 0.70 mm, 0.30 mm wall)
//   - Z above F.Cu (z_pcb_top = 2.10 mm): +0.05 mm standoff -> z_world = 2.15..5.35 mm (center z = 3.75 mm; datasheet max top 3.26 -> 5.36 mm)
//   - Y extents (+4.0 mm Option B shift): rear SMD pins 104.75, rear shell 105.35, front SH stakes 110.05 (pads <= 110.85), PCB edge 111.80, front mouth 112.65 mm
USBC_X          = -31.30;
USBC_Y_MOUTH    = 112.65;
USBC_W          = 8.94;
USBC_H          = 3.20;
USBC_R          = 1.00;
USBC_ZC         = FLOOR_T + PCB_T + 0.05 + USBC_H / 2.0; // 3.75 mm
USBC_CLR        = 0.23;   // Tight uniform radial print clearance around metal stadium (+0.20..0.25 mm target!)
// Optional 95A TPU USB-C sealing gasket collar (0.80 mm radial wall, 0.20 mm sealing lip interference, z_world = 1.55..5.95 -> +0.200 mm below z=6.15 perimeter gasket!)
USBC_GASK_INT        = 0.20;   // Radial sealing-lip contact onto 8.94x3.20 metal barrel (+0.10 mm/side clear of 8.34x2.56 plug opening!)
USBC_GASK_WALL0      = 0.80;   // Uniform radial wall on front sealing nose & top/bottom flats (2x 0.40 mm perimeters, z_world_top = 5.950 mm!)
USBC_GASK_WALL1_X    = 1.12;   // Captive +/-X rear retention shoulder wall (w1=10.78 > w0_rec=10.54 -> +0.12 mm/side lock; Z stays WALL0=0.80!)
USBC_GASK_Y0         = 111.83; // Rear face (+0.03 mm clear of 111.80 mm nominal FR-4 PCB edge!)
USBC_GASK_Y1         = 112.63; // Front face (0.02 mm behind 112.65 mm USB-C mouth -> 0.80 mm axial thickness, 0 plug obstruction!)
USBC_RECESS_CLR      = 0.20;   // Front retaining-seat radial clearance (w0_rec=10.54 < w1=10.78 -> positive mechanical shoulder lock; z_top=6.15 -> 0.60 mm roof!)
USBC_RECESS_REAR_X   = 0.22;   // Rear expansion-pocket +/-X clearance (w1_rec=11.22 -> 0.49 mm hood side walls >= 0.42 mm!)
USBC_RECESS_REAR_ZT  = 0.20;   // Rear expansion-pocket +Z clearance (z_top = 6.15 mm -> 0.600 mm = 3 full 0.20 mm PETG layers over USB-C recess!)
USBC_RECESS_REAR_ZB  = 0.35;   // Rear expansion-pocket -Z clearance into solid left_shell floor (z_bot = 1.00 mm -> ZERO hydrostatic lift!)
// Outer rear plug-boot relief (clears 12.2x6.5 R2.0/R2.4, 12.5x6.5 R2.0 AND USB-C spec max 12.85x7.00 R2.4 flush @ y=112.65 w/ +0.10 mm axial margin!)
USBC_BOOT_W          = 13.00;
USBC_BOOT_H          = 7.10;
USBC_BOOT_R          = 2.00;
USBC_BOOT_Y0         = 112.55; // 0.10 mm behind 112.65 mm metal nose -> 0.45 mm outer relief!
// Rear USB-C upper split hood on Left wrap-around cover (splits gasket recess 50/50 at z = USBC_ZC = 3.75 mm; inner collar & west leg drop to z=2.25!)
// +/-6.30 mm span gives 0.69 mm solid east/west hood walls (Classic & Arachne clean) and aligns the +/-0.20 mm shell pocket 1:1 with USBC_BOOT (-37.80..-24.80)!
USBC_HOOD_X0         = USBC_X - 6.30; // -37.60 mm
USBC_HOOD_X1         = USBC_X + 6.30; // -25.00 mm
USBC_HOOD_Y1         = USBC_BOOT_Y0;  // 108.55 mm

// --- Real STEP-Verified Shou Han MSK12C02 (LCSC C431540) Rear Slide Switch Aperture ---
// Measured directly from EasyEDA/LCSC C431540 AP214 STEP (SW-SMD_3P-L6.6-W2.7-LS7.8-P1.50.step) & Shou Han drawing:
//   - Body: 6.70 x 2.80 x 1.50 mm (tabs 7.80 mm, y = 104.80..107.60); actuator knob 1.30 x 1.00 mm, 1.60 mm travel -> x = [-43.30..-40.30], y <= 109.05, z = 2.25..3.50 mm
//   - Open-top vertical U-slot in left_shell (z >= 3.02..7.50) lets populated PCB + MSK12C02 drop straight down vertically (+Z, 0.000 mm^3 collision!);
//     removable left_cover carries the upper pill-throat roof (z = 4.42..6.75, 4.60 mm wide tongue) completing the tight 5.00 x 2.80 mm pill slot!
PWR_SW_X        = -41.80;
PWR_SLOT_W      = 5.00;   // Tight pill aperture x = [-44.30..-39.30] (+1.00 mm/side thumbnail clearance around 3.00 mm sweep!)
PWR_SLOT_H      = 2.80;   // z = [1.62..4.42] (leaves 1.62 mm solid sill below, clears SW_PWR1+0.50 probe, gives >=0.68 mm TPU port-plug cup floor!)
PWR_SW_ZC       = 3.02;   // Vertical center of 2.80 mm pill slot [1.62..4.42]
PWR_SLOT_R      = 0.90;
PWR_HOOD_X0     = PWR_SW_X - PWR_SLOT_W / 2.0 + 0.20; // -44.10 mm (+0.20 mm/side clearance in 5.00 mm U-slot, flush with expand=0.20 cover seat!)
PWR_HOOD_X1     = PWR_SW_X + PWR_SLOT_W / 2.0 - 0.20; // -39.50 mm

SHOW_USB_GASKET = false;  // Set -D SHOW_USB_GASKET=true for closeup renders with slip-in TPU USB-C sealing collar installed

// ============================================================================
// Geometry Helpers
// ============================================================================
function hand_x(lx, ly) = HAND_OX + lx * cos(-SPLAY_DEG) - ly * sin(-SPLAY_DEG);
function hand_y(lx, ly) = HAND_OY + lx * sin(-SPLAY_DEG) + ly * cos(-SPLAY_DEG);

// Use the same [x, y, angle] layout for the visible caps, keywell and TPU pockets.
FINGERS_ABS_L = [
    for (col = [0:5], row = [0:3])
        let (x = col * PITCH, y = row * PITCH + STAGGER[col])
        [hand_x(x, y), hand_y(x, y), -SPLAY_DEG]
];

module at_alpha_keys_left() {
    for (key = FINGERS_ABS_L)
        translate([key[0], key[1], 0])
        rotate([0, 0, key[2]])
            children();
}

module at_thumb_keys_left() {
    for (key = THUMBS_ABS_L)
        translate([key[0], key[1], 0])
        rotate([0, 0, key[2]])
            children();
}

module at_keys_left() {
    at_alpha_keys_left() children();
    at_thumb_keys_left() children();
}

// Round beyond the hinge first, then clip at x=0 to keep the spine flat.
// Tightened 2-segment convex front thumb arc (-45.5,0)->(-70.5,5.0)->(-116.2,18.5) hugs t4..t0
// and meets the intact SW diagonal chamfer (-116.2,18.5)->(-150.5,42.5) with zero concave step!
module shell_2d_left(inset = 0, corner_r = 2.5) {
    intersection() {
        translate([-HALF_W - 2, -2])
            square([HALF_W + 2, HALF_D + 4]);
        offset(r = -inset)
            offset(r = corner_r)
                offset(r = -corner_r)
                    polygon([
                        [   2.0,   0.0],
                        [ -45.5,   0.0],
                        [ -70.5,   5.0],
                        [-116.2,  18.5],
                        [-150.5,  42.5],
                        [-138.5, 109.0],
                        [-133.0, 113.0],
                        [   2.0, 113.0]
                    ]);
    }
}

// Extruded shell slab with 0.70 mm 45-deg support-free bottom outer perimeter chamfer (keeps x=0 hinge spine flat!)
module shell_slab_left(h = SLAB_H, ch = 0.70) {
    hull_overlap = 0.02; // Extend the chamfer into the slab to avoid a coplanar seam.
    union() {
        hull() {
            linear_extrude(height = hull_overlap)
                shell_2d_left(inset = ch, corner_r = 2.5);
            translate([0, 0, ch])
                linear_extrude(height = hull_overlap)
                    shell_2d_left(inset = 0, corner_r = 2.5);
        }
        translate([0, 0, ch])
            linear_extrude(height = h - ch)
                shell_2d_left(inset = 0, corner_r = 2.5);
    }
}

// Lower the front rim beneath t0..t4. The 45-degree end ramps preserve the
// full-height spine and magnet seats. A continuous 92 mm 45-deg undercut locks
// the thickened solid captive TPU retention bead across all five thumb keys.
THUMB_DIP_Z    = 5.10;
FRONT_SEG1_ANG = atan2(5.0, 25.0);    // 11.3099 deg mid front segment (-45.5, 0.0) -> (-70.5, 5.0) hugging t2
FRONT_SEG2_ANG = atan2(13.5, 45.7);   // 16.4567 deg west front segment (-70.5, 5.0) -> (-116.2, 18.5) hugging t1..t0
FRONT_WEST_U   = 32.6;                // West end of 45-deg thumb-dip ramp along Seg2 (hugs t0 symmetrically -> 0.0000 mm^2 daylight!)

// Wrap-around cover and TPU keycover dimensions
AUX_PIP_RECESS   = 0.25;                    // Both decks sit at z=6.75, five 0.20 mm layers thick.
TPU_CAP_IN_W     = 16.68;                   // Inner perimeter envelope width (+0.215 mm/flat over 16.25 r=0.25 cap -> >= 0.20 mm real mesh gap, 0.000 mm^3 @ +/-0.15 mm XY shift!)
TPU_CAP_IN_R     = 0.30;                    // Inner perimeter corner radius
TPU_DOME_WALL    = 0.45;                    // Outer keyfield perimeter wall (> 0.42 mm Classic line width -> 0 dropped walls in Arachne & Classic!)
TPU_DOME_OUT_W   = TPU_CAP_IN_W + 2 * TPU_DOME_WALL; // 17.58 mm outer keyfield perimeter width
TPU_DOME_OUT_R   = TPU_CAP_IN_R + TPU_DOME_WALL;     // 0.75 mm concentric outer corner radius (uniform 0.450 mm radial wall everywhere!)
TPU_KEYWELL_SLIP = 0.20;                    // Uniform 0.200 mm radial slip gap between TPU keycover outer perimeter & rigid wrap-around cover keywell!
KEYWELL_CLOSE_R  = 4.0;                     // Morphological closing radius merging all 31 keys into ONE clean open keywell (0 chiclet bars & 0 exposed PCB!)
COVER_TOP_Z      = SLAB_H - AUX_PIP_RECESS; // 6.75 mm planar top face on BOTH Left & Right wrap-around covers (+0.60 mm proud over 6.15 mm resting caps!)
COVER_BODY_T     = COVER_TOP_Z - (SLAB_H - COVER_T); // 1.00 mm exact 5-layer solid main plate & outer bezel (>= 0.80 mm!)
TPU_BASE_Z       = 5.25;                    // Bottom of TPU keycap dome pocket walls (z_world = 5.25 mm)
TPU_CEIL_Z       = 6.36;                    // Lowest interior ceiling / plunger-boss face (+0.210 mm over 6.15 mm wc caps -> matches flat keycover floor!)
TPU_ROOF_T       = 0.16;                    // 2x0.08 mm Extra Fine LH watertight bed-flat continuous top membrane thickness
TPU_BELLOWS_H    = 0.34;                    // Zero-bridge 45-deg circular bellows corrugation height (trough z_world=6.36..6.52, crest z_world=6.70..6.86)
TPU_TOP_Z        = TPU_CEIL_Z + TPU_ROOF_T + TPU_BELLOWS_H; // 6.86 mm exterior TPU crest -> +0.280 mm (+0.140 mm/side) folded TPU-to-TPU clearance at SLAB_H = 7.00 mm!
TPU_DOME_H       = TPU_TOP_Z - TPU_BASE_Z;  // 1.61 mm dome total height (z_local = 0.00 -> z_world = 5.25; z_local = 1.61 -> z_world = 6.86!)
TPU_BELLOWS_WALL_XY = 0.38;                 // CAD horizontal wall on exact 45-deg bellows slopes (slices 0.42-0.46 mm Arachne / 0.30-0.32 mm normal on 0.4 mm nozzle!)
TPU_BELLOWS_WAVES   = 2;                    // 2 concentric zero-bridge 45-deg circular bellows rings per key (cuts TPU mush ~10x vs flat 0.40 mm sheet!)
TPU_BELLOWS_PAD_R   = 3.55;                 // Central circular finger landing pad radius (Ø7.10 mm bed-flat pad over Ø4.5 mm PG1316S actuator)
TPU_BELLOWS_PITCH   = 1.44;                 // Radial pitch per wave (2 waves: r = 3.55..6.43 mm -> >=1.37 mm outer bed web to A1, 0-layer web cusps = 0.000 mm^2!)
TPU_PLUNGER_R_BOT   = 3.15;                 // Central underside plunger boss cap-facing radius (at z_world = 6.36 mm, exact 0.500 mm boss height!)
TPU_PLUNGER_R_TOP   = 3.45;                 // Central underside plunger boss roof-root radius (at z_world = 6.70 mm, prints straight up zero overhangs!)
TPU_PERIM_WAVE_W    = 0.68;                 // Continuous 45-deg perimeter edge-relief V-groove width inside outer wall (offset -0.45..-1.13 mm)
TPU_SHELF_Z      = 4.25;                    // Stepped inner TPU keycover cradle shelf on lower shell (0.92 mm outer shell seat rim @ z=5.70 mm!)
TPU_SKIRT_Z_BOT  = 4.30;                    // Bottom rim of TPU keycover 34.2-deg under-cover clamping skirt (+0.05 mm above z=4.25 shell shelf!)
TPU_SKIRT_Z_TOP  = 5.70;                    // Top hinge of TPU keycover 34.2-deg under-cover clamping skirt (-0.05 mm below z=5.75 cover underside!)

module thumb_dip_trench_left(z_bot = THUMB_DIP_Z, z_top = SLAB_H + 1.0, end_inset = 0.0) {
    dz = SLAB_H - z_bot;
    union() {
        // 1. East flat front segment (t4..t3): 45-deg ramp from x = -8.00 - end_inset (z=SLAB_H) down to z=z_bot
        translate([0, 4.5, 0])
        rotate([90, 0, 0])
        linear_extrude(height = 6.5)
            polygon([
                [-47.5,                   z_bot],
                [-8.00 - end_inset - dz,  z_bot],
                [-8.00 - end_inset,       SLAB_H],
                [-8.00 - end_inset,       z_top],
                [-47.5,                   z_top]
            ]);
        // 2. Mid angled front segment (t2, 11.31 deg: (-45.5,0) -> (-70.5,5.0), len = 25.495 mm)
        translate([-45.5, 0.0, 0])
        rotate([0, 0, -FRONT_SEG1_ANG])
        translate([0, 4.5, 0])
        rotate([90, 0, 0])
        linear_extrude(height = 6.5)
            polygon([
                [  2.0, z_bot],
                [-27.5, z_bot],
                [-27.5, z_top],
                [  2.0, z_top]
            ]);
        // 3. West angled front segment (t1..t0, 16.46 deg: (-70.5,5.0) -> (-116.2,18.5)): 45-deg ramp at u = -FRONT_WEST_U
        translate([-70.5, 5.0, 0])
        rotate([0, 0, -FRONT_SEG2_ANG])
        translate([0, 4.5, 0])
        rotate([90, 0, 0])
        linear_extrude(height = 6.5)
            polygon([
                [  2.0,                           z_bot],
                [-FRONT_WEST_U + end_inset + dz,  z_bot],
                [-FRONT_WEST_U + end_inset,       SLAB_H],
                [-FRONT_WEST_U + end_inset,       z_top],
                [  2.0,                           z_top]
            ]);
    }
}

// 2D plan exclusion of the open front thumb dip for the wrap-around top cover across ALL THREE tightened front segments (t4..t0).
module thumb_dip_plan_2d_left(margin = 0.0, depth = 10.0) {
    dz_top = SLAB_H - COVER_TOP_Z; // 0.25 mm
    union() {
        translate([-47.5, -2.0])
            square([47.5 - (8.00 + dz_top + margin), depth]);
        translate([-45.5, 0.0])
        rotate([0, 0, -FRONT_SEG1_ANG])
            translate([-27.5, -2.0])
                square([29.5, depth]);
        translate([-70.5, 5.0])
        rotate([0, 0, -FRONT_SEG2_ANG])
            translate([-FRONT_WEST_U + dz_top + margin, -2.0])
                square([FRONT_WEST_U - dz_top - margin + 2.0, depth]);
    }
}

// 2D plan span of the continuous 95 mm 3-segment front shell retention groove across ALL FIVE thumb keys (t0..t4).
// Extends past both 45-deg thumb-dip ramp feet (x=-7.40 East, u=FRONT_WEST_U+0.60 West) so the captive TPU front
// retention bead tucks >= 1.0 mm under the rigid PETG cover & Option C corner brows -> 0.0000 mm^2 ramp-foot daylight!
module front_groove_span_2d_left(trim_end = 0.0, depth = 7.0) {
    union() {
        translate([-48.0, -2.0])
            square([48.0 - (7.40 + trim_end), depth]);
        translate([-45.5, 0.0])
        rotate([0, 0, -FRONT_SEG1_ANG])
            translate([-28.0, -2.0])
                square([30.0, depth]);
        translate([-70.5, 5.0])
        rotate([0, 0, -FRONT_SEG2_ANG])
            translate([-(FRONT_WEST_U + 0.60) + trim_end, -2.0])
                square([(FRONT_WEST_U + 0.60) - trim_end + 2.5, depth]);
    }
}

// Continuous 45-deg self-supporting inner undercut retention groove along ALL THREE tightened front thumb-dip segments (t0..t4, z = 2.30..4.50 mm):
//   - Widens front thumb-dip inner lip locally to pcb_2d_left(0.94) (1.56 mm >= 1.50 mm solid PETG wall above groove) so the TPU neck stays >= 0.78 mm even at tilted S28!
//   - Cuts 0.555 mm outward from pcb_2d_left(0.94) to pcb_2d_left(1.495) -> leaves 1.005 mm >= 1.00 mm solid outer PETG wall behind groove everywhere!
//   - Follows the smooth r=2.65..3.25 mm rounded front bends seamlessly across 95 mm with 45-deg end tapers (0 supports, +Z PCB drop-in preserved!).
module front_thumb_dip_tpu_groove_left() {
    // 0. Local 0.09 mm front inner lip relief (0.85 -> 0.94) across the thumb-dip span so TPU neck clears S28 with >= 0.78 mm wall
    //    and clears the 45-deg shell ramp walls with 0.000000 mm^3 overlap while leaving cover seat ledges untouched!
    translate([0, 0, FLOOR_T + PCB_T])
        linear_extrude(height = THUMB_DIP_Z + 0.05 - (FLOOR_T + PCB_T))
            intersection() {
                pcb_2d_left(expand = 0.94);
                front_groove_span_2d_left(trim_end = -1.10, depth = 7.0);
            }
    translate([0, 0, THUMB_DIP_Z - 0.05])
        linear_extrude(height = SLAB_H + 0.20 - (THUMB_DIP_Z - 0.05))
            intersection() {
                pcb_2d_left(expand = 0.941);
                thumb_dip_plan_2d_left(margin = 0.20, depth = 7.0);
            }
    // 1. Lower 45-deg ramp (z = 2.30 -> 2.86, exp = 0.94 -> 1.495; faces upward = 0-deg overhang!)
    for (k = [0 : 11]) {
        z0 = 2.30 + k * (0.56 / 12.0);
        z1 = 2.30 + (k + 1) * (0.56 / 12.0) + 0.005;
        exp_k = 0.94 + 0.555 * ((k + 1) / 12.0);
        tr_k  = 0.56 * (1.0 - (k + 1) / 12.0);
        translate([0, 0, z0])
            linear_extrude(height = z1 - z0)
                intersection() {
                    pcb_2d_left(expand = exp_k);
                    front_groove_span_2d_left(trim_end = tr_k, depth = 7.0);
                }
    }
    // 2. Full-depth vertical groove back wall (z = 2.86 -> 3.94, exp = 1.495 -> 1.005 mm solid outer PETG wall behind!)
    translate([0, 0, 2.855])
        linear_extrude(height = 1.09)
            intersection() {
                pcb_2d_left(expand = 1.495);
                front_groove_span_2d_left(trim_end = 0.0, depth = 7.0);
            }
    // 3. Upper 45-deg self-supporting locking shelf (z = 3.94 -> 4.50, exp = 1.495 -> 0.94; exact 44.7 deg overhang, 0 supports!)
    for (k = [0 : 11]) {
        z0 = 3.94 + k * (0.56 / 12.0);
        z1 = 3.94 + (k + 1) * (0.56 / 12.0) + 0.005;
        exp_k = 1.495 - 0.555 * (k / 12.0);
        tr_k  = 0.56 * (k / 12.0);
        translate([0, 0, z0])
            linear_extrude(height = z1 - z0)
                intersection() {
                    pcb_2d_left(expand = exp_k);
                    front_groove_span_2d_left(trim_end = tr_k, depth = 7.0);
                }
    }
}

module front_thumb_dip_left() {
    union() {
        // 1. Primary 45-deg end-ramped dip down to z = THUMB_DIP_Z = 5.10 mm
        thumb_dip_trench_left(z_bot = THUMB_DIP_Z, z_top = SLAB_H + 1.0, end_inset = 0.0);

        // 2. Smooth 0.40 mm 45-deg outer top lip chamfer wrapping around the r = 2.5 corner (inset 0.25 mm from end-ramp crease -> strictly 2-manifold!)
        intersection() {
            thumb_dip_trench_left(z_bot = THUMB_DIP_Z - 0.40, z_top = SLAB_H + 1.0, end_inset = 0.25);
            difference() {
                translate([0, 0, THUMB_DIP_Z - 0.40])
                    linear_extrude(height = 0.55)
                        shell_2d_left(inset = -1.0, corner_r = 2.5);
                hull() {
                    translate([0, 0, THUMB_DIP_Z - 0.40])
                        linear_extrude(height = 0.02)
                            shell_2d_left(inset = 0.00, corner_r = 2.5);
                    translate([0, 0, THUMB_DIP_Z + 0.10])
                        linear_extrude(height = 0.02)
                            shell_2d_left(inset = 0.50, corner_r = 2.5);
                }
            }
        }

        // 3. Smooth 0.25 mm 45-deg inner top lip chamfer (preserves 0.30 mm vertical retention nose z=4.55..4.85 above 45-deg TPU groove!)
        intersection() {
            thumb_dip_trench_left(z_bot = THUMB_DIP_Z - 0.25, z_top = SLAB_H + 1.0, end_inset = 0.25);
            hull() {
                translate([0, 0, THUMB_DIP_Z - 0.25])
                    linear_extrude(height = 0.02)
                        pcb_2d_left(expand = 0.94);
                translate([0, 0, THUMB_DIP_Z + 0.10])
                    linear_extrude(height = 0.02)
                        pcb_2d_left(expand = 1.29);
            }
        }

        // 4. 45-deg self-supporting inner undercut retention groove locking the TPU keycover's front skirt against peel-up!
        front_thumb_dip_tpu_groove_left();
    }
}

// 0.35 mm deep debossed "I" (ON, x=-44.05 -> Pin 3 BAT_SW_IN) / "O" (OFF, x=-39.55 -> Pin 1 NC)
// indicators on Left wrap-around cover top face (y = 108.2, z_world = COVER_TOP_Z = 6.75) directly above SW_PWR1 throws!
// Backed by a local -0.25 mm underside pad -> full 0.90 mm solid cover backing (>= 0.88 mm), >= 0.62 mm uniform strokes!
module pwr_io_labels_deboss_left() {
    depth = 0.35;
    yc = 108.20;
    // "I" (ON) directly above Pin 3 / west ON throw @ x = -44.05 (0.66 x 2.20 mm rounded bar -> exact 0.660 mm stroke!)
    translate([-44.05, yc, COVER_BODY_T - depth])
        linear_extrude(height = depth + 0.10)
            offset(r = 0.12, $fn = 16) offset(r = -0.12, $fn = 16)
                square([0.66, 2.20], center = true);
    // "O" (OFF) directly above Pin 1 / east OFF throw @ x = -39.55 (Ø2.24 outer / Ø1.00 inner -> exact 0.620 mm uniform 360-deg ring!)
    translate([-39.55, yc, COVER_BODY_T - depth])
        linear_extrude(height = depth + 0.10)
            difference() {
                circle(d = 2.24, $fn = 36);
                circle(d = 1.00, $fn = 36);
            }
}

// 0.35 mm deep debossed "RST" label on Left wrap-around cover top face beside SW_RST1 pinhole (-41.5, 101.6)
// Bold Liberation Sans Bold (size = 3.3, +0.09 mm stroke thicken -> >= 0.60 mm min stroke across ALL of R, S, T; 0.90 mm solid backing via local pad!)
module rst_label_deboss_left() {
    depth = 0.35;
    translate([-34.0, 101.6, COVER_BODY_T - depth])
        linear_extrude(height = depth + 0.10)
            offset(r = 0.09, $fn = 16)
                text("RST", size = 3.3, font = "Liberation Sans:style=Bold",
                     spacing = 1.12, halign = "center", valign = "center", $fn = 24);
}

module pcb_2d_left(expand = 0, include_port_tabs = false, include_mag_notches = false) {
    difference() {
        union() {
            offset(r = expand)
                offset(r = 1.8)
                    offset(r = -1.8)
                        polygon(PCB_PTS_L);
            if (include_port_tabs) {
                // Match the rounded SW_PWR1 board tab ([-47.10..-36.50], y<=112.10, r=0.60)
                // with uniform >= 0.200 mm clearance so the east corner stays tight to Edge.Cuts.
                offset(r = min(expand, 0.202), $fn = 72)
                    offset(r = 0.60, $fn = 72) offset(r = -0.60, $fn = 72)
                        translate([-41.8 - 5.3, 109.0])
                            square([10.6, 3.1]);
                // Match the rounded USB-C board edge at y=111.80 with +0.20 mm drop-in clearance (y=112.00).
                offset(r = 0.60) offset(r = -0.60)
                    translate([-31.3 - 5.5 - expand, 109.0])
                        square([11.0 + 2 * expand, 2.8 + min(expand, 0.20)]);
            }
        }
        if (include_mag_notches) {
            for (mp = MAG_POS_L)
                translate([mp[0], mp[1]])
                    circle(r = 3.90 - expand);
        }
    }
}

module all_keycap_cutouts_2d_left(w = 16.50, r = 0.35) {
    at_keys_left()
        offset(r = r) offset(r = -r)
            square([w, w], center = true);
}

// Close gaps within the Alpha (4x6) and Thumb (7-key) clusters separately so Option B's
// (-2.5 X, +4.0 Y) spacing leaves a solid 3.11 mm wrap-around top-cover divider bar
// framing two distinct keywells (Alpha well + Thumb well) with 0.200 mm TPU slip clearance!
module tpu_alpha_top_2d_left(dr = 0.0) {
    module footprint() {
        offset(r = -KEYWELL_CLOSE_R, $fn = 36)
            offset(r = KEYWELL_CLOSE_R + TPU_DOME_OUT_R, $fn = 36)
                at_alpha_keys_left()
                    square([TPU_DOME_OUT_W - 2 * TPU_DOME_OUT_R, TPU_DOME_OUT_W - 2 * TPU_DOME_OUT_R], center = true);
    }

    if (abs(dr) <= 1e-4)
        footprint();
    else
        offset(r = dr, $fn = 24) footprint();
}

module tpu_thumb_top_2d_left(dr = 0.0) {
    module footprint() {
        offset(r = -KEYWELL_CLOSE_R, $fn = 36)
            offset(r = KEYWELL_CLOSE_R + TPU_DOME_OUT_R, $fn = 36)
                at_thumb_keys_left()
                    square([TPU_DOME_OUT_W - 2 * TPU_DOME_OUT_R, TPU_DOME_OUT_W - 2 * TPU_DOME_OUT_R], center = true);
    }

    if (abs(dr) <= 1e-4)
        footprint();
    else
        offset(r = dr, $fn = 24) footprint();
}

module tpu_keycover_top_2d_left(dr = 0.0) {
    union() {
        tpu_alpha_top_2d_left(dr);
        tpu_thumb_top_2d_left(dr);
    }
}

// The rigid two-well keycluster cutout follows both membranes with a uniform 0.200 mm slip gap,
// leaving a continuous 3.10+ mm (~7-perimeter) PETG divider bar connecting the electronics bay to the outer chamfer bezel.
module keycluster_cutout_2d_left(clr_extra = 0.0) {
    offset(r = TPU_KEYWELL_SLIP + clr_extra, $fn = 36)
        tpu_keycover_top_2d_left(0.0);
}

// The electronics bay excludes the rear port hoods. It bounds the spill dam
// and keeps the keycover shelf and clamp clear of the electronics.
module cover_2d_left(expand = 0) {
    offset(r = expand)
        offset(r = 0.9)
            offset(r = -0.9)
                polygon(COVER_PTS_L);
}

// The wrap-around cover spans the bay, bezel, and alpha-thumb divider, with port hoods on the left only.
module wrap_cover_2d_left(expand = 0, with_usbc_hood = false) {
    offset(r = expand)
    union() {
        difference() {
            offset(r = 0.35, $fn = 16)
            offset(r = -0.35, $fn = 16)
            difference() {
                intersection() {
                    shell_2d_left(inset = 0, corner_r = 2.5);
                    translate([-HALF_W - 2, -2])
                        square([HALF_W + 2 - 3.8, HALF_D + 4]);
                }
                // Keep center FFC flex arch x=[-7.5..+7.5], y=[45.5..52.5] & shell FFC tunnel y=[43.8..54.2] 100% open!
                translate([-8.0, FFC_Y - FFC_CH_W / 2.0])
                    square([9.0, FFC_CH_W]);
                // Preserve the rear wall for ports and snaps.
                translate([-46.8, 111.2])
                    square([47.8, 4.0]);
                // Open cleanly at the 45-deg front thumb-dip ramps (leaves z = 5.10 mm front thumb dip unobstructed & 0-overhang!)
                thumb_dip_plan_2d_left(margin = 0.0, depth = 10.0);
            }
            // Parametric two-well cutout around Alpha (24) & Thumb (7) keys (subtracted AFTER outer fillet -> exact 0.200 mm TPU slip gap!)
            keycluster_cutout_2d_left(clr_extra = 0.0);
        }
        if (with_usbc_hood) {
            // Overlap the rear port cap 0.40 mm into the bezel to avoid
            // a sharp re-entrant corner at (-46.80, 112.05).
            offset(r = 0.45)
                offset(r = -0.45)
                    translate([-47.20, 110.00])
                        square([USBC_HOOD_X1 - (-47.20), 112.05 - 110.00]);
            offset(r = 0.30)
                offset(r = -0.30)
                    translate([PWR_HOOD_X0, 110.00])
                        square([PWR_HOOD_X1 - PWR_HOOD_X0, HALF_D - 110.00]);
            offset(r = 0.45)
                offset(r = -0.45)
                    translate([USBC_HOOD_X0, 110.00])
                        square([USBC_HOOD_X1 - USBC_HOOD_X0, USBC_HOOD_Y1 - 110.00]);
        }
    }
}

// --- USB-C Stadium & Stepped Gasket Recess Geometry Helpers ---
module stadium_2d(w, h, r) {
    rr = min(r, min(w, h) / 2.0 - 0.001);
    offset(r = rr)
        offset(r = -rr)
            square([w, h], center = true);
}

// Extrude a centered stadium along +Y from y0 to y1 at (cx, zc)
module stadium_y(cx, zc, w, h, r, y0, y1) {
    translate([cx, y1, zc])
    rotate([90, 0, 0])
    linear_extrude(height = y1 - y0)
        stadium_2d(w, h, r);
}

// Tight inner stadium clearance around real STEP 8.94 x 3.20 (r = 1.00) USB-C metal barrel (+0.23 mm uniform radial clearance!)
// Below z = USBC_ZC (3.75 mm), opens straight vertically at full 9.40 mm width so left_elec_cover lowers cleanly onto seated C165948!
module usbc_inner_collar_cutout(y0 = 110.95, y1 = 111.88) {
    w_c = USBC_W + 2 * USBC_CLR;
    h_c = USBC_H + 2 * USBC_CLR;
    r_c = USBC_R + USBC_CLR;
    union() {
        stadium_y(USBC_X, USBC_ZC, w_c, h_c, r_c, y0, y1);
        // Straight vertical drop-on clearance below barrel equator z = 3.75 down to PCB
        translate([USBC_X - w_c / 2.0, y0, 1.80])
            cube([w_c, y1 - y0, USBC_ZC - 1.80]);
    }
}

// Dedicated stepped/chamfered stadium recess split 50/50 between left_shell (z<=3.75) & left_elec_cover (z>=3.75)
// Front retaining seat uses clr = 0.20 mm (w0_rec=10.54 < w1=10.78 positive +/-X lock, z_top=6.15 -> 0.60 mm = 3 full PETG layers!).
// Rear expansion pocket caps +Z at z_top = 6.15 mm (+0.20 mm +Z clr, 0.600 mm roof) while expanding laterally (+/-X +0.22 mm -> 0.49 mm hood walls)
// and downward into solid left_shell floor (-Z -0.35 mm -> z_bot = 1.00 mm) for ZERO hydrostatic lift!
module usbc_recess_cutout(clr = USBC_RECESS_CLR, y_end = USBC_BOOT_Y0 + 0.05) {
    w_in = USBC_W - 2 * USBC_GASK_INT;
    h_in = USBC_H - 2 * USBC_GASK_INT;
    r_in = USBC_R - USBC_GASK_INT;
    w0 = w_in + 2 * (USBC_GASK_WALL0 + clr);                    // 10.54 mm
    h0 = h_in + 2 * (USBC_GASK_WALL0 + clr);                    // 4.80 mm (z_top = 6.150 mm -> 0.600 mm roof!)
    r0 = r_in + USBC_GASK_WALL0 + clr;                          // 1.80 mm
    w1 = w_in + 2 * (USBC_GASK_WALL1_X + USBC_RECESS_REAR_X);   // 11.22 mm (0.49 mm hood side walls >= 0.42 mm!)
    h1_hi = h_in + 2 * (USBC_GASK_WALL0 + USBC_RECESS_REAR_ZT); // 4.80 mm (z_top = 6.150 mm -> 0.600 mm roof!)
    r1_hi = r_in + USBC_GASK_WALL0 + USBC_RECESS_REAR_ZT;       // 1.80 mm
    zb_shift = USBC_RECESS_REAR_ZB;                             // 0.35 mm downward floor expansion into left_shell
    union() {
        // Rear captive retention + elastomer expansion pocket (y = 111.82 .. 112.18)
        stadium_y(USBC_X, USBC_ZC, w1, h1_hi, r1_hi, 111.82, 112.18);
        stadium_y(USBC_X, USBC_ZC - zb_shift, w1, h1_hi, r1_hi, 111.82, 112.18);
        // Self-supporting chamfer transition from rear expansion pocket (112.18) to front retaining seat (112.36)
        hull() {
            stadium_y(USBC_X, USBC_ZC, w1, h1_hi, r1_hi, 112.17, 112.19);
            stadium_y(USBC_X, USBC_ZC - zb_shift, w1, h1_hi, r1_hi, 112.17, 112.19);
            stadium_y(USBC_X, USBC_ZC, w0, h0, r0, 112.35, 112.37);
        }
        // Front retaining seat (y = 112.36 .. y_end)
        stadium_y(USBC_X, USBC_ZC, w0, h0, r0, 112.36, y_end);
        // Front slip-in entry chamfer at outer mouth (y = 112.41 .. 112.55): +0.15 mm +/-X flare, -0.20 mm -Z flare (z_top stays 6.150 -> 0.600 mm roof!)
        hull() {
            stadium_y(USBC_X, USBC_ZC, w0, h0, r0, 112.40, 112.42);
            stadium_y(USBC_X, USBC_ZC - 0.10, w0 + 0.30, h0 + 0.20, r0 + 0.10, USBC_BOOT_Y0 - 0.01, y_end);
        }
    }
}

// Outer 0.45 mm plug-boot relief (y = 112.55..113.50, 13.00 x 7.10 R2.00) clearing 12.2x6.5 R2.0/R2.4, 12.5x6.5 R2.0 & USB-C max 12.85x7.00 R2.4!
// Straight vertical walls above upper tangent z = 5.30 mm unioned cleanly in 2D -> 0 overhang facets & strictly 2-manifold!
module usbc_boot_relief_cutout() {
    translate([USBC_X, HALF_D + 0.50, USBC_ZC])
    rotate([90, 0, 0])
    linear_extrude(height = (HALF_D + 0.50) - USBC_BOOT_Y0)
        union() {
            stadium_2d(USBC_BOOT_W, USBC_BOOT_H, USBC_BOOT_R);
            translate([-USBC_BOOT_W / 2.0, USBC_BOOT_H / 2.0 - USBC_BOOT_R])
                square([USBC_BOOT_W, 3.0]);
        }
}

// Accurate brushed-metal stadium visual model of HRO TYPE-C-31-M-12 (8.94 x 3.20, r = 1.00, hollow mouth + center tongue)
module usbc_receptacle_visual() {
    y_back = USBC_Y_MOUTH - 7.30; // 105.35 mm
    // Brushed stainless steel outer stadium shell with hollow 8.34 x 2.56 (r = 0.70) plug mouth
    color([0.78, 0.80, 0.84])
    difference() {
        union() {
            stadium_y(USBC_X, USBC_ZC, USBC_W, USBC_H, USBC_R, y_back, USBC_Y_MOUTH);
            // 4x TH shield stakes below F.Cu (z = 1.25..2.30)
            for (sx = [-4.32, 4.32]) {
                translate([USBC_X + sx - 0.15, 110.05 - 0.40, FLOOR_T + 0.15])
                    cube([0.30, 0.80, 1.05]);
                translate([USBC_X + sx - 0.15, 105.87 - 0.525, FLOOR_T + 0.15])
                    cube([0.30, 1.05, 1.05]);
            }
        }
        // Hollow interior receptacle mouth (8.34 x 2.56, r = 0.70, depth 6.20 mm)
        stadium_y(USBC_X, USBC_ZC, 8.34, 2.56, 0.70, USBC_Y_MOUTH - 6.20, USBC_Y_MOUTH + 0.20);
    }
    // Dark LCP plastic rear housing & centered 6.69 x 0.70 mm contact tongue (recessed 0.30 mm behind mouth -> 108.35 mm)
    color([0.12, 0.13, 0.15]) {
        stadium_y(USBC_X, USBC_ZC, 8.30, 2.52, 0.68, y_back + 0.05, USBC_Y_MOUTH - 5.90);
        translate([USBC_X - 6.69/2, USBC_Y_MOUTH - 6.00, USBC_ZC - 0.35])
            cube([6.69, 5.70, 0.70]);
    }
    // Gold contact strips on top/bottom of tongue + rear 16-pin SMD gull-wing leads (y = 100.75..101.35)
    color([0.85, 0.72, 0.26]) {
        for (px = [-3.25, -2.45, -1.75, -1.25, -0.75, -0.25, 0.25, 0.75, 1.25, 1.75, 2.45, 3.25]) {
            translate([USBC_X + px - 0.12, y_back - 0.60, FLOOR_T + PCB_T])
                cube([0.24, 0.65, 0.20]);
            translate([USBC_X + px - 0.10, USBC_Y_MOUTH - 4.80, USBC_ZC - 0.38])
                cube([0.20, 4.10, 0.76]);
        }
    }
}

// Parametric angled-edge cantilever snap tab (0.72 mm thick, 3.25 mm long, +0.11 mm barb w/ 0.60 mm 3-layer lead-in taper!) + 45-deg shell pocket
// Derived directly from PCB_PTS_L edge p0 -> p1 (where +y_local points outward into shell wall at y_local = wall_off = 0.85 mm!)
// Multi-layer lead-in ramp (z_local = -2.65..-3.25 -> z_stl = 3.65..4.25, 0.60 mm Z = 3 full 0.20 mm layers -> progressive taper, zero square shoulder!)
module edge_snap_tab_left(p0, p1, s0, w = 6.0, wall_off = 0.85, is_pocket = false) {
    ang = atan2(p1[1] - p0[1], p1[0] - p0[0]);
    translate([p0[0], p0[1], 0])
    rotate([0, 0, ang])
    if (!is_pocket) {
        translate([s0, 0, 0])
        rotate([90, 0, 90])
        linear_extrude(height = w)
            polygon([
                [wall_off - 0.72,  0.08],
                [wall_off - 0.02,  0.08],
                [wall_off,         0.00],
                [wall_off,        -2.35],
                [wall_off + 0.11, -2.49],
                [wall_off + 0.11, -2.65],
                [wall_off,        -3.25],
                [wall_off - 0.72, -3.25]
            ]);
    } else {
        z0 = SLAB_H - COVER_T; // 5.75 mm
        translate([s0 - 0.25, 0, 0])
        rotate([90, 0, 90])
        linear_extrude(height = w + 0.50)
            polygon([
                [wall_off - 0.10, z0 - 3.35],
                [wall_off + 0.18, z0 - 3.35],
                [wall_off + 0.18, z0 - 2.46],
                [wall_off - 0.10, z0 - 2.18]
            ]);
    }
}

// Nine cantilever snaps per half. Each 3.25 mm arm has a 0.72 mm root,
// a 0.11 mm barb and a 0.60 mm lead-in. Keep the tips above the PCB.
module cover_snap_ribs_left(is_pocket = false) {
    if (!is_pocket) {
        // 1, 2 & 5: Three 6.0 mm spine cantilever snap tabs (x=[-4.97..-4.25], y=[64..70], [90..96] & SE [7..13] anchoring Dip E!)
        for (y0 = [7.0, 64.0, 90.0]) {
            translate([0, y0 + 6.0, 0])
            rotate([90, 0, 0])
            linear_extrude(height = 6.0)
                polygon([
                    [-4.97,  0.08],
                    [-4.27,  0.08],
                    [-4.25,  0.00],
                    [-4.25, -2.35],
                    [-4.14, -2.49],
                    [-4.14, -2.65],
                    [-4.25, -3.25],
                    [-4.97, -3.25]
                ]);
        }
        // 3, 4, 6 & 7: Four rear cantilever snap tabs (2x straddling E73 + Rear-Center [-67..-61] + Rear-West [-89..-83], y=[110.48..111.20])
        for (rx = [[-89.0, 6.0], [-67.0, 6.0], [-25.0, 3.3], [-7.85, 2.3]]) {
            translate([rx[0], 0, 0])
            rotate([90, 0, 90])
            linear_extrude(height = rx[1])
                polygon([
                    [110.48,  0.08],
                    [111.18,  0.08],
                    [111.20,  0.00],
                    [111.20, -2.35],
                    [111.31, -2.49],
                    [111.31, -2.65],
                    [111.20, -3.25],
                    [110.48, -3.25]
                ]);
        }
        // 8: West-Upper outer perimeter snap tab (derived parametrically from PCB_PTS_L[4]->[5], s=46..52 mm)
        edge_snap_tab_left(PCB_PTS_L[4], PCB_PTS_L[5], s0 = 46.0, w = 6.0, wall_off = 0.85, is_pocket = false);
        // 9: Front-SW straight-chamfer outer perimeter snap tab centered cleanly between MAG2 and MAG0 (PCB_PTS_L[3]->[4], s=6.55..12.55 mm)
        edge_snap_tab_left(PCB_PTS_L[3], PCB_PTS_L[4], s0 = 6.55, w = 6.0, wall_off = 0.85, is_pocket = false);
    } else {
        // Matching 45-deg self-supporting shell detent pockets (+0.07 mm radial, +0.10 mm axial seated clearance, z_world = 2.40..3.57 mm!)
        z0 = SLAB_H - COVER_T; // 5.75 mm
        for (y0 = [7.0, 64.0, 90.0]) {
            translate([0, y0 + 6.25, 0])
            rotate([90, 0, 0])
            linear_extrude(height = 6.50)
                polygon([
                    [-4.35, z0 - 3.35],
                    [-4.07, z0 - 3.35],
                    [-4.07, z0 - 2.46],
                    [-4.35, z0 - 2.18]
                ]);
        }
        for (rx = [[-89.25, 6.5], [-67.25, 6.5], [-25.25, 3.8], [-8.10, 2.8]]) {
            translate([rx[0], 0, 0])
            rotate([90, 0, 90])
            linear_extrude(height = rx[1])
                polygon([
                    [111.10, z0 - 3.35],
                    [111.38, z0 - 3.35],
                    [111.38, z0 - 2.46],
                    [111.10, z0 - 2.18]
                ]);
        }
        edge_snap_tab_left(PCB_PTS_L[4], PCB_PTS_L[5], s0 = 46.0, w = 6.0, wall_off = 0.85, is_pocket = true);
        edge_snap_tab_left(PCB_PTS_L[3], PCB_PTS_L[4], s0 = 6.55, w = 6.0, wall_off = 0.85, is_pocket = true);
    }
}

// Integral downward perimeter spill-dam skirt & non-spine cover support wall (inward of the 45-deg side-perimeter TPU gasket groove!)
// Occupies expand = [-1.55 .. -0.80] (0.75 mm wall), reaching z_world = 2.25..5.75 mm (0.15 mm above PCB top 2.10 mm).
// 0.000 mm^3 overlap with the outer TPU perimeter gasket (inner expand = -0.44)! 100% support-free printed top-down!
module cover_spill_dam_skirt_left(outer_off = -0.80, wall_t = 0.75, h_dam = 3.50) {
    translate([0, 0, -h_dam])
        linear_extrude(height = h_dam + 0.30)
            difference() {
                cover_2d_left(expand = outer_off);
                cover_2d_left(expand = outer_off - wall_t);
            }
}

// Right-hand switch centers and cap IDs. Hat mode uses interchangeable
// caps with a hollow skirt around the switch body. Lead reliefs on all
// four sides accommodate both switch orientations.
AUX_BTNS_R = [
    [11.2, 85.0, 1],
    [11.2, 74.0, 2],
    [11.2, 63.0, 3],
    [35.0, 103.0, 4]
];
AUX_AP_W      = 7.56;                   // Cover waist width at z_stl = 1.25 mm (dead-flat underside, 0 chamfer!)
AUX_AP_D      = 5.61;                   // Cover waist depth at z_stl = 1.25 mm (5.39 mm solid bridge between SW_AUX1..3!)
AUX_AP_R      = 0.75;
AUX_AP_SLOPE  = 0.62;                   // 58.2-deg self-supporting upper funnel (0.124 mm/layer -> 0 overhangs!)
AUX_AP_TOP_W  = AUX_AP_W + 2 * AUX_AP_SLOPE * COVER_T; // 9.11 mm at z_stl = 0 (3.84 mm solid Layer-1 bridge!)
AUX_AP_TOP_D  = AUX_AP_D + 2 * AUX_AP_SLOPE * COVER_T; // 7.16 mm at z_stl = 0
AUX_AP_TOP_R  = AUX_AP_R + AUX_AP_SLOPE * COVER_T;     // 1.525 mm
AUX_CLR       = 0.20;
AUX_CAP_W     = AUX_AP_W - 2 * AUX_CLR; // 7.16 mm (Hat mode crown inside 7.56 mm waist, +0.20 mm radial sliding clearance!)
AUX_CAP_D     = AUX_AP_D - 2 * AUX_CLR; // 5.21 mm
AUX_CAP_R     = AUX_AP_R - AUX_CLR;     // 0.55 mm
AUX_FLG_W     = 9.35;                   // Wide enough to enclose 7.34 x 7.34 mm hollow hat skirt + capture under 7.56 x 5.61 mm cover underside!
AUX_FLG_D     = 7.40;
AUX_FLG_R     = AUX_CAP_R + (AUX_FLG_W - AUX_CAP_W) / 2.0; // 1.645 mm
AUX_CAP_Z_BOT = 3.90;                   // Plunger boss tip: +0.30 mm above nominal TS-1187A (3.60 mm) -> z_bot_max = 4.10 mm (+0.22 mm over 3.88 mm worst-case!)
AUX_CAP_Z_TOP = 6.70;                   // -0.30 mm sub-flush below SLAB_H = 7.00 mm (floated max 6.90 mm -> 0.20 mm folded gap, 0.000 mm^3 collision!)
AUX_CAP_H     = AUX_CAP_Z_TOP - AUX_CAP_Z_BOT; // 2.80 mm plunger-tip-to-crown height
AUX_HAT_IN_W  = 5.64;                   // +0.27 mm/side slip pocket over 5.10 +/- 0.10 mm TS-1187A body (clears +/-0.15 + +/-2 deg combined!)
AUX_HAT_IN_R  = 0.15;                   // Crisp inner corner clearance even at +/-0.15 mm diagonal play
AUX_HAT_WALL  = 0.85;                   // >= 0.80 mm (2 clean 0.42 mm PETG perimeters!)
AUX_HAT_OUT_W = AUX_HAT_IN_W + 2 * AUX_HAT_WALL; // 7.34 mm (strictly inside 9.35 x 7.40 mm captive brim -> 0-deg upward print!)
AUX_HAT_OUT_R = 0.80;
AUX_HAT_DROP  = 0.78;                   // Skirt bottom sits 0.78 mm below plunger tip (z_world = 3.12 mm seated / 2.82 mm resting on 3.60 mm switch -> 0.48 mm body overlap!)
AUX_HAT_CEIL_Z = 4.45;                  // Inner hat roof ceiling (+0.55 mm above plunger tip -> >= +0.42 mm shoulder overtravel!)
AUX_HAT_CHF   = 0.20;                   // 45-deg lead-in mouth chamfer (5.64 -> 6.04 mm entry, 0.65 mm bottom rim)
AUX_HAT_REL_H = 0.40;                   // Skirt rim gull-wing lead relief height (top of upside-down print -> 0 overhangs!)
AUX_HAT_REL_T0 = 1.00;                  // Rim relief tangential start |t| = 1.00..2.75 mm (1.75 mm wide along all 4 walls)
AUX_HAT_REL_T1 = 2.75;                  // Rim relief tangential end (100% interchangeable across 90-deg SW_AUX1..3 & 0-deg SW_AUX4!)

// In pip mode the Ø5.40 crown stops against the Ø5.00 guide throat.
// The 45-degree TPU bellows anchors in dovetails on the cover and button.
// Keep at least 0.25 mm lateral clearance between moving TPU and PETG.
// Check actuation force and splash resistance on a physical print.
AUX_PIP_PAD_DROP   = 0.45;              // Underside anchor pad drop below z_local=0 -> z_stl = 1.45 mm (0.85 mm = 4-layer PETG roof before cover dovetail TPU starts!)
AUX_PIP_MOUTH_D    = 6.80;              // Cover wide straight upper bore (z_stl = 0.00..1.04 mm -> 4.20 mm solid bridge between SW_AUX1..3 >> 3.20 mm, 0.70 mm L1 gap!)
AUX_PIP_THROAT_D   = 5.00;              // Cover lower straight guide throat (z_stl = 1.94..2.18 mm -> 2-layer Cura z=1.90/2.10 & Orca z=1.95/2.15 stop proof!)
AUX_PIP_CROWN_D    = 5.40;              // Button 2-layer straight crown (z_stl = 0.00..0.38 mm -> 0.700 mm L1 gap, >= +0.160 Cura / +0.200 Orca mm/side rear stop!)
AUX_PIP_SHAFT_D    = 4.48;              // Button straight sliding guide shaft (z_stl = 0.65..1.65 mm -> 0.260 mm radial clearance in Ø5.00 mm throat, clears +/-0.252 mm!)
AUX_PIP_Z_FUN0     = 1.04;              // z_stl where 45-deg cover funnel starts (1.04..1.94 mm -> 0.90 mm/side exact 45.0 deg; 0/81 raw & Cura hits @ 0.950 mm LOW drop!)
AUX_PIP_Z_FUN1     = 1.94;              // z_stl where straight throat starts (Cura z=1.90 r=2.54 / z=2.10 r=2.50; Orca z=1.95 & 2.15 r=2.50!)
AUX_PIP_Z_COL_CHF  = 1.87;              // z_stl where outer guide collar begins 45-deg inward relief chamfer (r=3.25 -> 2.94 @ z=2.18 -> >=0.26 mm XY gap!)
AUX_PIP_Z_COL_BOT  = 2.18;              // z_stl bottom of downward PETG guide collar (z_world = 4.57 mm, +0.69 mm above 3.88 mm HIGH switch!)
AUX_PIP_Z_BTN_BOT  = 1.65;              // z_stl flat PETG button underside (z_world = 5.10 mm; exact Snapmaker U1 layer 0.25+7*0.20=1.65!)
AUX_TPU_SEAL_T     = 0.28;              // 0.28 mm (0.278 mm net) flat TPU cover anchor flange (z_stl = 1.45..1.73) & button hub disc (z_stl = 1.65..1.93; >=0.26 mm for 0.20 & 0.25 LH!)
AUX_TPU_BEL_W      = 0.46;              // Uniform 0.46 mm extruded TPU wall on BOTH legs -> t_normal = 0.325 mm (Classic & Arachne safe, Orca --strict clean, 0 overhangs!)
AUX_TPU_BEL_R_OUT  = 4.14;              // Bellows outer leg centerline @ cover underside (z_stl=1.45 -> outer r=4.37 < 4.52 SW_AUX4 skirt, inner r=3.91 = +0.25 mm clear of collar!)
AUX_TPU_BEL_R_MID  = 3.74;              // Bellows outer leg knee @ z_stl=1.87 (inner r=3.51 = +0.260 mm clear of r=3.25 PETG guide collar!)
AUX_TPU_BEL_R_AP   = 2.72;              // Bellows V-pleat apex centerline @ z_stl=2.89 (z_world=3.86 rest -> 3.662 mm HIGH deflected bottom fiber w/ 0.0210 mm nub comp >> 3.53 mm shoulder!)
AUX_TPU_BEL_Z_AP   = 2.89;              // z_stl of sealed V-pleat apex crown (Orca prints exact 2.85, Cura prints exact 2.80; ALL 4 faces <= 45.00 deg, closed 0.46 mm ring!)
AUX_TPU_BEL_R_IN   = 1.76;              // Bellows inner leg centerline @ z_hub=1.93 (exact 45.0 deg to apex r=2.72 @ 2.89; at z=2.18 outer r=2.24 < 2.50 throat -> +0.260 mm XY gap!)
AUX_TPU_NUB_D0     = 2.60;              // Tapered TPU plunger nub base @ z_stl=1.85 (z_world=4.90 mm)
AUX_TPU_NUB_DT     = 1.66;              // Straight >=2-perimeter solid Ø1.66 mm plunger tip (0.000 mm unfilled center across Orca/Prusa/Cura Classic & Arachne!)
AUX_PIP_Z_BOT      = 4.08;              // +0.200 mm over worst-case 3.88 mm TS-1187A stack-up (0.48 mm nominal pre-travel; <= 0.93 mm low-stack drop < 1.36 mm crown stop!)
AUX_TPU_MATE_CLR   = 0.002;             // 2 um anti-coplanar-sliver mating gap (invisible to slicers; guarantees 0.000000 mm^3 overlap in manifold3d 3.5.5 & 4.0.0!)
// Zero-extra-thickness, 100% support-free 45-deg internal CAD dovetail mechanical interlocks:
//   - Cover border dovetails: z_stl = 0.85..1.45 mm (z_world = 5.30..5.90 mm; 0.85 mm solid exterior PETG roof = 4 full layers in Cura & OrcaSlicer!)
//   - Button-center conical dovetails: z_stl = 1.05..1.65 mm (z_world = 5.10..5.70 mm; 0.80 mm solid PETG below 0.25 mm pips, 1.16 mm radial wall!)
AUX_DT_H           = 0.60;              // 0.60 mm dovetail depth (3 crisp 0.20 mm dual-tool layers!)
AUX_DT_NECK_W      = 0.90;              // Cover dovetail neck width @ z_stl = 1.45 mm (r = 0.45 mm -> >= 2x 0.42 mm walls!)
AUX_DT_BTN_DN      = 0.96;              // Button-center conical dovetail neck @ z_stl = 1.65 mm (2.24 - 0.48 = 1.76 mm radial wall!)

module rrect_2d(w, d, r = 0.6) {
    offset(r = r, $fn = 24)
        offset(r = -r, $fn = 24)
            square([w, d], center = true);
}

// Single straight 45-deg internal dovetail frustum-stadium segment (z_base = z0, opens downward at z0, widens upward to z0 + h)
module dovetail_seg_45(p0, p1, r_neck = AUX_DT_NECK_W / 2.0, h = AUX_DT_H, extend_bot = 0.0) {
    union() {
        hull() {
            translate([p0[0], p0[1], 0])
                cylinder(r1 = r_neck, r2 = r_neck + h, h = h, $fn = 28);
            translate([p1[0], p1[1], 0])
                cylinder(r1 = r_neck, r2 = r_neck + h, h = h, $fn = 28);
        }
        if (extend_bot > 0) {
            hull() {
                translate([p0[0], p0[1], -extend_bot])
                    cylinder(r = r_neck, h = extend_bot + 0.005, $fn = 28);
                translate([p1[0], p1[1], -extend_bot])
                    cylinder(r = r_neck, h = extend_bot + 0.005, $fn = 28);
            }
        }
    }
}

// Single 45-deg conical internal dovetail anchor (opens downward at z=0, widens upward to z=h)
module dovetail_cone_45(cx, cy, d_neck = AUX_DT_BTN_DN, h = AUX_DT_H, extend_bot = 0.0) {
    translate([cx, cy, 0])
    union() {
        cylinder(d1 = d_neck, d2 = d_neck + 2 * h, h = h, $fn = 32);
        if (extend_bot > 0)
            translate([0, 0, -extend_bot])
                cylinder(d = d_neck, h = extend_bot + 0.005, $fn = 32);
    }
}

// Cover-border 45-deg internal dovetail channels & spine anchor in right_elec_cover local coords (seated at z_local = -AUX_PIP_PAD_DROP -> z_stl = 0.85..1.45 mm!)
module aux_cover_dovetails_3d(extend_bot = 0.0, clr_r = 0.0, clr_z = 0.0) {
    r_n = AUX_DT_NECK_W / 2.0 + clr_r; // 0.45 mm neck -> 1.05 mm base (2.10 mm wide @ z_stl = 0.85 mm)
    h_dt = AUX_DT_H + clr_z;
    translate([0, 0, -AUX_PIP_PAD_DROP - (clr_z == 0 ? AUX_TPU_MATE_CLR : 0.0)])
    union() {
        // Pad 1 (SW_AUX1..3): Continuous U-shaped 45-deg dovetail perimeter rail (South + East + North) + West-spine 45-deg conical anchor!
        dovetail_seg_45([ 7.45, 57.55], [17.35, 57.55], r_neck = r_n, h = h_dt, extend_bot = extend_bot);
        dovetail_seg_45([17.35, 57.55], [17.35, 90.45], r_neck = r_n, h = h_dt, extend_bot = extend_bot);
        dovetail_seg_45([17.35, 90.45], [ 7.45, 90.45], r_neck = r_n, h = h_dt, extend_bot = extend_bot);
        dovetail_cone_45( 6.15, 79.50, d_neck = 2 * r_n, h = h_dt, extend_bot = extend_bot);
        // Pad 2 (SW_AUX4): Continuous U-shaped 45-deg dovetail perimeter rail (West + North + East; South clear of spill-dam skirt!)
        dovetail_seg_45([28.80, 101.60], [28.80, 108.55], r_neck = r_n, h = h_dt, extend_bot = extend_bot);
        dovetail_seg_45([28.80, 108.55], [41.20, 108.55], r_neck = r_n, h = h_dt, extend_bot = extend_bot);
        dovetail_seg_45([41.20, 108.55], [41.20, 101.60], r_neck = r_n, h = h_dt, extend_bot = extend_bot);
    }
}

// The hat aperture is rectangular. The round pip aperture tapers to a straight guide throat.
module aux_button_aperture(cx, cy) {
    if (AUX_BTN_MODE == "hat") {
        translate([cx, cy, 0])
        hull() {
            translate([0, 0, -0.02])
                linear_extrude(height = 0.02)
                    rrect_2d(AUX_AP_W, AUX_AP_D, r = AUX_AP_R);
            translate([0, 0, COVER_T + 0.02])
                linear_extrude(height = 0.02)
                    rrect_2d(AUX_AP_TOP_W + 2 * 0.02 * AUX_AP_SLOPE, AUX_AP_TOP_D + 2 * 0.02 * AUX_AP_SLOPE, r = AUX_AP_TOP_R + 0.02 * AUX_AP_SLOPE);
        }
    } else {
        z_top  = COVER_T - AUX_PIP_RECESS; // 1.00 mm (z_stl = 0.00 -> z_world = 6.75 mm)
        z_fun0 = z_top - AUX_PIP_Z_FUN0;   // -0.04 mm (z_stl = 1.04)
        z_fun1 = z_top - AUX_PIP_Z_FUN1;   // -0.94 mm (z_stl = 1.94)
        z_bot  = z_top - AUX_PIP_Z_COL_BOT;// -1.18 mm (z_stl = 2.18 -> z_world = 4.57 mm)
        translate([cx, cy, 0])
        union() {
            // 1. Upper wide straight bore (Ø6.80 mm, z_stl = 0.00..1.04 -> 0/81 tilted low-stack 0.450 mm overtravel collisions on raw & Cura!)
            translate([0, 0, z_fun0 - 0.01])
                cylinder(d = AUX_PIP_MOUTH_D, h = (z_top + 0.05) - (z_fun0 - 0.01), $fn = 48);
            // 2. Exact 45.0-deg self-supporting funnel (Ø6.80 -> Ø5.00 mm over 0.90 mm, 0 overhangs!)
            translate([0, 0, z_fun1])
                cylinder(d1 = AUX_PIP_THROAT_D, d2 = AUX_PIP_MOUTH_D, h = z_fun0 - z_fun1 + 0.005, $fn = 48);
            // 3. Straight vertical guide throat (Ø5.00 mm, z_stl = 1.94..2.18 -> 2-layer Cura z=1.90/2.10 & Orca z=1.95/2.15 stop proof!)
            translate([0, 0, z_bot - 0.05])
                cylinder(d = AUX_PIP_THROAT_D, h = (z_fun1 + 0.01) - (z_bot - 0.05), $fn = 48);
        }
    }
}

// Downward PETG guide collar sleeve around each PIP aperture (z_stl = 1.45..2.18 mm -> 45-deg self-supporting exterior w/ >= 0.26 mm XY clearance to outer bellows!)
module aux_pip_guide_collar(cx, cy) {
    z_top  = COVER_T - AUX_PIP_RECESS; // 1.00 mm
    z_und  = -AUX_PIP_PAD_DROP;        // -0.45 mm (z_stl = 1.45 mm)
    z_chf  = z_top - AUX_PIP_Z_COL_CHF;// -0.87 mm (z_stl = 1.87 mm)
    z_bot  = z_top - AUX_PIP_Z_COL_BOT;// -1.18 mm (z_stl = 2.18 mm)
    r_145  = 3.66;                     // 0.67 mm wall emerging from 1.45 mm solid deck (+0.25 mm clear of r=3.91 outer bellows inner wall!)
    r_187  = AUX_PIP_THROAT_D / 2.0 + 0.75; // 3.25 mm at z_stl=1.87 (exact 44.3 deg inward from r=3.66 -> 0 overhangs!)
    r_218  = r_187 - (AUX_PIP_Z_COL_BOT - AUX_PIP_Z_COL_CHF); // 2.94 mm at z_stl=2.18 (exact 45.0 deg inward relief, 0.44 mm tip wall, +0.26 mm clear!)
    translate([cx, cy, 0])
    union() {
        // Tapered upper collar exterior (r=3.66 @ z_stl=1.45 -> r=3.25 @ z_stl=1.87: 44.3 deg inward -> 0 overhangs!)
        translate([0, 0, z_chf])
            cylinder(r1 = r_187, r2 = r_145, h = (z_und + 0.05) - z_chf, $fn = 48);
        // Tapered lower collar relief chamfer (r=3.25 @ z_stl=1.87 -> r=2.94 @ z_stl=2.18: exact 45.0 deg inward -> 0 overhangs, >= 0.26 mm XY gap!)
        translate([0, 0, z_bot])
            cylinder(r1 = r_218, r2 = r_187, h = (z_chf + 0.01) - z_bot, $fn = 48);
    }
}

// Single Print-in-Place (PIP) Circular SW_AUX button in Right-cover-local coords (z_local = z_top - z_stl, z_top = 1.00 mm -> z_world = 6.75 mm):
//   - Printed inverted dead-flat on build plate at z_stl = 0.00 (z_world = 6.75 mm -> -0.25 mm recessed below SLAB_H = 7.00 mm!)
//   - 2-layer straight crown Ø5.40 mm (z_stl = 0.00..0.38 -> 0.700 mm L1 anti-fusion moat; >= +0.160 Cura / +0.200 Orca mm/side rear stop!)
//   - Straight vertical guide shaft Ø4.48 mm (0.260 mm radial clearance inside Ø5.00 throat -> 0/81 raw & Cura overtravel collisions!)
//   - 45-deg conical internal dovetail cavity at z_stl = 1.05..1.65 mm (Ø2.16 -> Ø0.96 mm; 0.80 mm solid PETG below 0.25 mm pips, 1.16 mm radial wall!)
module aux_button_pip(idx = 1) {
    z_top   = COVER_T - AUX_PIP_RECESS;     // +1.00 mm (z_stl = 0.00 -> z_world = 6.75 mm)
    z_cr_b  = z_top - 0.38;                 // +0.62 mm (z_stl = 0.38 mm; full 2-layer straight crown land on Cura 0.10/0.30 & Orca 0.125/0.35!)
    z_sh_t  = z_top - 0.65;                 // +0.35 mm (z_stl = 0.65 mm; start of straight guide shaft)
    z_btn_b = z_top - AUX_PIP_Z_BTN_BOT;    // -0.65 mm (z_stl = 1.65 mm; dead-flat button underside @ z_world = 5.10 mm!)
    difference() {
        union() {
            // 1. 2-layer straight vertical crown Ø5.40 mm (z_stl = 0.00..0.38 -> Cura/Orca middle-plane -Z stop proof!)
            translate([0, 0, z_cr_b])
                cylinder(d = AUX_PIP_CROWN_D, h = z_top - z_cr_b, $fn = 48);
            // 2. Self-supporting inward crown-to-shaft transition (z_stl = 0.38..0.65 -> negative overhang = 0 overhangs!)
            translate([0, 0, z_sh_t])
                cylinder(d1 = AUX_PIP_SHAFT_D, d2 = AUX_PIP_CROWN_D, h = (z_cr_b + 0.005) - z_sh_t, $fn = 48);
            // 3. Straight sliding guide shaft Ø4.48 mm down to dead-flat z_stl = 1.65 mm underside (0.260 mm radial clearance in Ø5.00 throat!)
            translate([0, 0, z_btn_b])
                cylinder(d = AUX_PIP_SHAFT_D, h = (z_sh_t + 0.005) - z_btn_b, $fn = 48);
        }
        // Subtle 0.25 mm deep tactile 1..4 pip markings on top face (z_stl = 0.00..0.25 -> 0.80 mm solid PETG above dovetail roof!)
        pip_d = 0.88;
        pip_z = z_top - 0.25;
        if (idx == 1) {
            translate([0, 0, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
        } else if (idx == 2) {
            for (px = [-0.90, 0.90])
                translate([px, 0, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
        } else if (idx == 3) {
            for (px = [-1.42, 0.0, 1.42])
                translate([px, 0, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
        } else {
            for (px = [-0.82, 0.82], py = [-0.82, 0.82])
                translate([px, py, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
        }
        // 45-deg conical internal dovetail cavity (z_stl = 1.05..1.65 -> Ø2.16 base @ z_stl=1.05 -> Ø0.96 neck @ z_stl=1.65; +2 um wall anti-sliver clr!)
        translate([0, 0, z_btn_b])
            dovetail_cone_45(0, 0, d_neck = AUX_DT_BTN_DN + 4 * AUX_TPU_MATE_CLR, h = AUX_DT_H + 2 * AUX_TPU_MATE_CLR, extend_bot = 0.02);
    }
}

// 2D outer footprint of the two continuous 95A TPU splash-resistant anchor pads (covers all 45-deg cover dovetails & bellows outer rims!)
module tpu_aux_seal_outer_2d(expand = 0.0) {
    offset(delta = expand) {
        // Pad 1 (SW_AUX1..3 + U-shaped 45-deg dovetail perimeter rail & West-spine anchor): x=[5.20..18.70], y=[56.20..91.80]
        translate([11.95, 74.00])
            rrect_2d(13.50, 35.60, r = 1.00);
        // Pad 2 (SW_AUX4 + U-shaped 45-deg dovetail perimeter rail + circular bellows rim): clear of spill-dam skirt!
        union() {
            translate([35.00, 104.60])
                rrect_2d(15.20, 10.60, r = 1.40);
            translate([35.0, 103.0])
                circle(r = AUX_TPU_BEL_R_OUT + AUX_TPU_BEL_W / 2.0 + 0.07, $fn = 48);
        }
    }
}

// Single circular convoluted 45-deg V-pleated 95A TPU splash-resistant bellows + central hub + solid >=2-perimeter plunger nub (Right-cover-local coords!)
// Printed inverted (z_stl = z_top - z_local rising UP):
//   - Outer leg rises from cover underside (z_stl=1.45, r=4.14) past guide collar (z_stl=1.87, r=3.74, +0.26 mm clear!) then 45.0 deg inward to apex (z_stl=2.89, r=2.72)!
//   - Inner leg rises from flat button hub rim (z_stl=1.85, r=1.68) at exact 45.0 deg outward with UNIFORM 0.46 mm width to apex (z_stl=2.89, r=2.72; +0.26 mm clear of throat!)
//   - ZERO open-air bridging! ZERO overhangs! Closed 0.46 mm ring at Orca Z=2.85 & Cura Z=2.80!
module aux_tpu_bellows_unit() {
    z_top     = COVER_T - AUX_PIP_RECESS;      // +1.00 mm (z_stl = 0.00)
    z_cov     = -AUX_PIP_PAD_DROP;             // -0.45 mm (z_stl = 1.45 mm; flat cover underside @ z_world = 5.30 mm)
    z_cov_tpu = z_cov - AUX_TPU_MATE_CLR;      // -0.452 mm (2 um anti-coplanar-sliver offset; 0.000000 mm^3 overlap!)
    z_knee    = z_top - AUX_PIP_Z_COL_CHF;     // -0.87 mm (z_stl = 1.87 mm; outer knee clearing PETG collar r=3.25 by +0.26 mm!)
    z_apex    = z_top - AUX_TPU_BEL_Z_AP;      // -1.89 mm (z_stl = 2.89 mm; V-pleat apex @ z_world = 3.86 mm -> 3.662 mm HIGH deflected bottom fiber w/ 0.0210 mm nub comp!)
    z_btn     = z_top - AUX_PIP_Z_BTN_BOT;     // -0.65 mm (z_stl = 1.65 mm; flat button underside @ z_world = 5.10 mm)
    z_btn_tpu = z_btn - AUX_TPU_MATE_CLR;      // -0.652 mm (2 um anti-coplanar-sliver offset; 0.000000 mm^3 overlap!)
    z_hub_b   = z_btn - AUX_TPU_SEAL_T;        // -0.93 mm (z_stl = 1.93 mm; solid 0.28 mm central button hub disc)
    z_pl_tip  = AUX_PIP_Z_BOT - (SLAB_H - COVER_T); // -1.67 mm (z_stl = 2.67 mm; z_world = 4.080 mm, +0.200 mm over 3.88 mm wc!)
    z_nub_st  = z_top - 2.40;                  // -1.40 mm (z_stl = 2.40 mm; z_world = 4.35 mm -> 0.27 mm straight solid >=2-perimeter Ø1.66 mm tip, exact 45.0-deg taper!)
    hw = AUX_TPU_BEL_W / 2.0;                  // 0.23 mm half horizontal wall width (0.46 mm uniform wall -> t_normal = 0.325 mm @ 45 deg, Orca --strict clean!)
    r_out = AUX_TPU_BEL_R_OUT;                 // 4.14 mm
    r_mid = AUX_TPU_BEL_R_MID;                 // 3.74 mm
    r_ap  = AUX_TPU_BEL_R_AP;                  // 2.72 mm
    r_in  = AUX_TPU_BEL_R_IN;                  // 1.76 mm
    union() {
        // 1. Monolithic uniform-wall convoluted 45-deg V-pleated circular bellows + outer anchor foot + central button hub disc (strictly 2-manifold watertight!)
        rotate_extrude($fn = 48)
            polygon([
                [r_out + hw + 0.05, z_cov_tpu],
                [r_out + hw + 0.05, z_cov - AUX_TPU_SEAL_T + 0.02],
                [r_out + hw,        z_cov - AUX_TPU_SEAL_T - 0.02],
                [r_mid + hw,        z_knee],
                [r_ap  + hw,        z_apex],
                [r_ap  - hw,        z_apex],
                [r_in  - hw,        z_hub_b],
                [0.00,              z_hub_b],
                [0.00,              z_btn_tpu],
                [r_in  + hw,        z_btn_tpu],
                [r_in  + hw,        z_hub_b],              // Vertical hub rim -> exact UNIFORM 0.46 mm inner leg (no 0.580 mm root bulge!)
                [r_ap,              z_apex + hw],          // Exact 45.000 deg inner V-valley crotch (ALL 4 bellows faces <= 45.0 deg!)
                [r_mid - hw,        z_knee],
                [r_out - hw,        z_cov_tpu]
            ]);
        // 2. 45-deg conical internal dovetail anchor rising into button center (z_stl = 1.05..1.65 mm -> 0.000000 mm^3 overlap, positive Z-lock!)
        translate([0, 0, z_btn_tpu])
            dovetail_cone_45(0, 0, d_neck = AUX_DT_BTN_DN, h = AUX_DT_H, extend_bot = 0.02);
        // 3. Integrated solid >=2-perimeter tapered TPU central actuator plunger nub (Ø2.60 -> Ø1.66 mm solid tip @ z_world = 4.080 mm!)
        translate([0, 0, z_nub_st])
            cylinder(d1 = AUX_TPU_NUB_DT, d2 = AUX_TPU_NUB_D0, h = (z_hub_b - z_nub_st) + 0.02, $fn = 36);
        translate([0, 0, z_pl_tip])
            cylinder(d = AUX_TPU_NUB_DT, h = (z_nub_st - z_pl_tip) + 0.02, $fn = 36);
    }
}

// Co-print with the right cover, preserving the seal's height above the bed.
module tpu_aux_seal() {
    z_cov     = -AUX_PIP_PAD_DROP;             // -0.45 mm (z_stl = 1.45 mm; z_world = 5.30 mm)
    r_cut     = AUX_TPU_BEL_R_OUT + 0.05;      // Cut through the foot, clear of both circular edges.
    color([0.16, 0.78, 0.72, 0.90])
    union() {
        // 1. 45-deg internal CAD dovetail anchors locked inside Right cover border (z_stl = 0.85..1.45 mm)
        aux_cover_dovetails_3d(extend_bot = 0.02, clr_r = 0.0, clr_z = 0.0);
        // 2. Flat 0.20 mm cover anchor flange strictly ON dead-flat PETG cover underside (z_stl = 1.45..1.65 mm; 0 open-air bridging!)
        translate([0, 0, z_cov - AUX_TPU_SEAL_T])
            linear_extrude(height = AUX_TPU_SEAL_T - AUX_TPU_MATE_CLR)
                difference() {
                    tpu_aux_seal_outer_2d(expand = 0.0);
                    for (b = AUX_BTNS_R)
                        translate([b[0], b[1]])
                            circle(r = r_cut, $fn = 48);
                }
        // 3. 4x convoluted 45-deg V-pleated splash-resistant bellows + button-center conical dovetails + solid >=2-perimeter plunger nubs!
        for (b = AUX_BTNS_R)
            translate([b[0], b[1], 0])
                aux_tpu_bellows_unit();
    }
}

// Single captive self-centering "hat" SW_AUX button cap in world-Z-relative coords (z = 0 is plunger tip @ world z = 3.90 mm;
// skirt rim drops to z = -AUX_HAT_DROP = -0.78 mm -> world z = 3.12 mm; crown top @ z = AUX_CAP_H = 2.80 mm -> world z = 6.70 mm).
// Printed inverted top-face-down (z_stl = AUX_CAP_H - z_c -> z_stl = 0..3.58 mm): hat pocket opens UPWARD, max slope 45 deg -> 100% support-free!
module aux_button_cap(idx = 1) {
    flg_step   = (AUX_FLG_W - AUX_CAP_W) / 2.0; // 1.095 mm concentric 45-deg ramp
    z_ramp_top = (SLAB_H - COVER_T + AUX_CLR - 0.20) - AUX_CAP_Z_BOT; // 5.75 - 3.90 = 1.85 mm -> exact dz_stop = 0.200 -> z_bot_max = 4.100 mm (+0.220 over 3.88 wc!)
    z_ramp_bot = z_ramp_top - flg_step; // 0.755 mm (z_world = 4.655 mm)
    z_ceil     = AUX_HAT_CEIL_Z - AUX_CAP_Z_BOT; // 0.55 mm (z_world = 4.45 mm)
    union() {
        difference() {
            union() {
                // Self-centering hollow hat outer skirt body (7.34 x 7.34 mm, r = 0.80 mm; z_local = -0.78..0.985 -> fused into solid captive flange!)
                translate([0, 0, -AUX_HAT_DROP])
                    linear_extrude(height = (z_ramp_bot + 0.05) - (-AUX_HAT_DROP))
                        rrect_2d(AUX_HAT_OUT_W, AUX_HAT_OUT_W, r = AUX_HAT_OUT_R);
                // Solid underside retention flange base (9.35 x 7.40 mm)
                translate([0, 0, z_ramp_bot - 0.05])
                    linear_extrude(height = 0.25)
                        rrect_2d(AUX_FLG_W, AUX_FLG_D, r = AUX_FLG_R);
                // Exact 45-deg self-supporting captive flange ramp (stops at z_world = 5.67 = -0.08 mm below dead-flat z = 5.75 cover underside!)
                hull() {
                    translate([0, 0, z_ramp_bot])
                        linear_extrude(height = 0.02)
                            rrect_2d(AUX_FLG_W, AUX_FLG_D, r = AUX_FLG_R);
                    translate([0, 0, z_ramp_top - 0.02])
                        linear_extrude(height = 0.02)
                            rrect_2d(AUX_CAP_W, AUX_CAP_D, r = AUX_CAP_R);
                }
                // Straight sliding guide shaft (7.26 x 5.31 mm -> 0.15 mm radial sliding clearance inside 7.56 x 5.61 mm cover waist!)
                translate([0, 0, z_ramp_top - 0.02])
                    linear_extrude(height = (AUX_CAP_H - 0.20) - (z_ramp_top - 0.02) + 0.02)
                        rrect_2d(AUX_CAP_W, AUX_CAP_D, r = AUX_CAP_R);
                // Subtle 0.20 mm 45-deg beveled top crown (flat 6.86 x 4.91 face on build plate!)
                hull() {
                    translate([0, 0, AUX_CAP_H - 0.20])
                        linear_extrude(height = 0.02)
                            rrect_2d(AUX_CAP_W, AUX_CAP_D, r = AUX_CAP_R);
                    translate([0, 0, AUX_CAP_H - 0.02])
                        linear_extrude(height = 0.02)
                            rrect_2d(AUX_CAP_W - 0.40, AUX_CAP_D - 0.40, r = AUX_CAP_R - 0.20);
                }
            }
            // Hollow square hat pocket (5.64 x 5.64 mm, r = 0.15 mm -> +0.27 mm/side slip clearance over 5.10 x 5.10 mm TS-1187A body)
            translate([0, 0, -AUX_HAT_DROP - 0.05])
                linear_extrude(height = z_ceil - (-AUX_HAT_DROP - 0.05))
                    rrect_2d(AUX_HAT_IN_W, AUX_HAT_IN_W, r = AUX_HAT_IN_R);
            // 0.20 mm 45-deg self-supporting lead-in mouth chamfer (widens entry to 6.04 x 6.04 mm so hat drops straight onto TS-1187A!)
            hull() {
                translate([0, 0, -AUX_HAT_DROP - 0.04])
                    linear_extrude(height = 0.04)
                        rrect_2d(AUX_HAT_IN_W + 2 * (AUX_HAT_CHF + 0.04), AUX_HAT_IN_W + 2 * (AUX_HAT_CHF + 0.04), r = AUX_HAT_IN_R + AUX_HAT_CHF + 0.04);
                translate([0, 0, -AUX_HAT_DROP + AUX_HAT_CHF])
                    linear_extrude(height = 0.02)
                        rrect_2d(AUX_HAT_IN_W, AUX_HAT_IN_W, r = AUX_HAT_IN_R);
            }
            // 8 symmetric skirt rim reliefs (0.40 mm tall x 1.75 mm wide at |t| = 1.00..2.75 mm along all 4 skirt walls):
            // clears TS-1187A gull-wing lead/solder envelopes in BOTH 90-deg (SW_AUX1..3) and 0-deg (SW_AUX4) orientations
            // (open top of upside-down print -> 0 overhangs, preserves 0.27 mm pocket-to-body gap & lifts low-stack tilted stroke well past 0.30 mm!)
            for (s = [-1, 1], t_s = [-1, 1]) {
                translate([s > 0 ? AUX_HAT_REL_T1 : -(AUX_HAT_OUT_W / 2.0 + 0.50),
                           t_s > 0 ? AUX_HAT_REL_T0 : -AUX_HAT_REL_T1,
                           -AUX_HAT_DROP - 0.05])
                    cube([(AUX_HAT_OUT_W / 2.0 + 0.50) - AUX_HAT_REL_T1,
                          AUX_HAT_REL_T1 - AUX_HAT_REL_T0,
                          AUX_HAT_REL_H + 0.05]);
                translate([t_s > 0 ? AUX_HAT_REL_T0 : -AUX_HAT_REL_T1,
                           s > 0 ? AUX_HAT_REL_T1 : -(AUX_HAT_OUT_W / 2.0 + 0.50),
                           -AUX_HAT_DROP - 0.05])
                    cube([AUX_HAT_REL_T1 - AUX_HAT_REL_T0,
                          (AUX_HAT_OUT_W / 2.0 + 0.50) - AUX_HAT_REL_T1,
                          AUX_HAT_REL_H + 0.05]);
            }
            // Subtle 0.25 mm deep tactile 1..4 pip markings on top face (support-free first-layer deboss!)
            pip_d = 0.95;
            pip_z = AUX_CAP_H - 0.25;
            if (idx == 1) {
                translate([0, 0, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
            } else if (idx == 2) {
                for (px = [-1.05, 1.05])
                    translate([px, 0, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
            } else if (idx == 3) {
                for (px = [-1.70, 0.0, 1.70])
                    translate([px, 0, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
            } else {
                for (px = [-0.95, 0.95], py = [-0.85, 0.85])
                    translate([px, py, pip_z]) cylinder(d = pip_d, h = 0.35, $fn = 20);
            }
        }
        // Central narrowed Ø1.30 mm plunger contact boss inside the hat roof (r=0.65 + 0.15 play + 0.10 tilt = 0.90 < 1.00 mm TS-1187A radius;
        // tip @ z_local = 0 -> z_world = 3.85 mm, 0.15 mm 45-deg root fillet into z_ceil = 0.55 mm roof -> 0-deg/45-deg upward print!)
        cylinder(d = 1.30, h = z_ceil + 0.10, $fn = 28);
        translate([0, 0, z_ceil - 0.15])
            cylinder(d1 = 1.30, d2 = 1.60, h = 0.16, $fn = 28);
    }
}

// All 4 seated SW_AUX button caps (hat mode) or co-printed 95A TPU convoluted V-pleat bellows (pip mode) in Right half assembled coords
module aux_buttons_assembled() {
    if (AUX_BTN_MODE == "hat") {
        color([0.26, 0.64, 0.74])
        for (b = AUX_BTNS_R)
            translate([b[0], b[1], AUX_CAP_Z_BOT])
                aux_button_cap(idx = b[2]);
    } else {
        translate([0, 0, SLAB_H - COVER_T])
            tpu_aux_seal();
    }
}

// Printable plate of all 4 captive SW_AUX button caps laid flat top-face-down on z = 0 (stls/fold60_aux_buttons.stl)
module aux_buttons_print_plate() {
    color([0.26, 0.64, 0.74])
    for (i = [0 : 3])
        translate([i * 12.0, 0, AUX_CAP_H])
        rotate([0, 180, 0])
            aux_button_cap(idx = i + 1);
}

// ThinkPad-style underside switch-tray drain slots (3x 4.0 x 1.5 mm rounded slots through floor, outside electronics bay)
module drain_slots_left() {
    for (dp = [[-130.5, 44.0], [-64.0, 10.5], [-128.5, 100.0]])
        translate([dp[0] - 2.0, dp[1] - 0.75, -0.2])
            rbox(4.0, 1.5, FLOOR_T + 0.4, r = 0.70);
}

module rbox(w, d, h, r = 1.2) {
    linear_extrude(height = h)
        offset(r = r)
            offset(r = -r)
                square([w, d]);
}

module pg1316_cap_local(z) {
    color([0.95, 0.96, 0.98])
    translate([-CAP_W/2, -CAP_W/2, z])
        rbox(CAP_W, CAP_W, CAP_H, r = CAP_R);
}

// Hinge knuckle solid: exact 45.0-deg lower-quadrant tangent support chord eliminates unsupported Cura/OrcaSlicer
// lower-barrel perimeter shifts (<= 0.200 mm/layer @ 0.20 mm layers!) while keeping full r = KNUCKLE_R radial wall
// (>= 0.91 mm everywhere) and 0.000 mm^3 0..180 deg clamshell fold clearance!
module hinge_knuckle_solid(y0, y1, side_sign = -1) {
    len = y1 - y0;
    x_t = KNUCKLE_R / sqrt(2);
    z_t = SLAB_H - x_t;
    z_seam = SLAB_H - KNUCKLE_R * sqrt(2); // 3.889 mm
    translate([0, y1, 0])
    rotate([90, 0, 0])
    linear_extrude(height = len) {
        union() {
            translate([0, SLAB_H])
                circle(r = KNUCKLE_R);
            // 45.0-deg self-supporting lower-quadrant tangent chord on seam-facing (-side_sign) side (0 overhangs > 45 deg!)
            polygon([
                [ side_sign * 0.20, z_seam - 0.20],
                [-side_sign * x_t,  z_t],
                [ side_sign * 0.20, SLAB_H]
            ]);
            intersection() {
                translate([-5.0, 0])
                    square([10.0, SLAB_H]);
                hull() {
                    translate([0, SLAB_H])
                        circle(r = KNUCKLE_R);
                    polygon([
                        [side_sign * 0.2, SLAB_H - KNUCKLE_R],
                        [side_sign * 3.8, SLAB_H - KNUCKLE_R - 1.6],
                        [side_sign * 3.8, SLAB_H],
                        [side_sign * 0.2, SLAB_H]
                    ]);
                }
            }
        }
    }
}

module hinge_knuckle_relief(y0, y1) {
    len = (y1 - y0) + 2 * HINGE_CLR;
    r_rel = KNUCKLE_R + 0.30; // 2.50 mm
    x_tr = r_rel / sqrt(2);
    z_tr = SLAB_H - x_tr;
    z_rel_seam = SLAB_H - (KNUCKLE_R + 0.22) * sqrt(2); // 3.578 mm (+0.22 mm normal clr to 45-deg tangent chord!)
    translate([0, y1 + HINGE_CLR, 0])
    rotate([90, 0, 0])
    linear_extrude(height = len) {
        union() {
            translate([0, SLAB_H])
                circle(r = r_rel);
            translate([-r_rel, SLAB_H])
                square([2 * r_rel, r_rel + 1.0]);
            // Matching symmetric 45-deg self-supporting relief for opposing knuckle's 45-deg tangent chord (0-deg overhang!)
            polygon([
                [0.0,   z_rel_seam],
                [x_tr,  z_tr],
                [x_tr,  SLAB_H],
                [-x_tr, SLAB_H],
                [-x_tr, z_tr]
            ]);
        }
    }
}

// Exact 45-deg self-supporting trimmed teardrop horizontal filament pin bore (PIN_BORE_D = 2.00 mm, r = 1.00 mm):
//   - Anchored at exact $fn=36 circle vertices (+/-r*cos(50), r*sin(50)) -> ZERO micro-slivers / ZERO degenerate facets!
//   - True 45-deg tangent walls rising to a 0.32 mm flat crown (x = +/-0.16, z = 1.249 mm < 1 nozzle width!)
//   - With KNUCKLE_R = 2.20 mm ($fn=36 apothem 2.192 mm), radial crown wall = 2.192 - hypot(0.16, 1.249) = 0.933 mm (>= 0.90 mm!)
module hinge_pin_bore(y0, y1, d = PIN_BORE_D) {
    r = d / 2.0;
    x_t = r * cos(50);
    z_t = r * sin(50);
    x_cap = 0.16;
    z_cap = z_t + (x_t - x_cap);
    translate([0, y1, SLAB_H])
    rotate([90, 0, 0])
    linear_extrude(height = y1 - y0)
        union() {
            circle(r = r, $fn = 36);
            polygon([
                [ 0.0,   0.0],
                [-x_t,   z_t],
                [-x_cap, z_cap],
                [ x_cap, z_cap],
                [ x_t,   z_t]
            ]);
        }
}

// The outer flare captures the heat-formed end of the filament pin.
module hinge_pin_capture_cbore(y0, y1, outer_at_y0 = true) {
    d_out = 2.56;
    // Tuck the tapered end inside the bore to avoid coincident circular edges.
    diameter_reduction = 0.06;
    d_in = PIN_BORE_D - diameter_reduction;
    translate([0, y1, SLAB_H])
    rotate([90, 0, 0])
        cylinder(d1 = outer_at_y0 ? d_in : d_out, d2 = outer_at_y0 ? d_out : d_in, h = y1 - y0);
}

module keywells_left(z0 = FLOOR_T, h = SLAB_H + 1, with_port_tabs = false) {
    // Allow 0.25 mm around the PCB, widening to 0.85 mm above it for the caps.
    // Cut the four magnet bosses from both levels at once to avoid circular seams.
    difference() {
        union() {
            // The rear port tabs need vertical clearance throughout insertion.
            translate([0, 0, z0])
                linear_extrude(height = h)
                    intersection() {
                        pcb_2d_left(expand = 0.25, include_port_tabs = with_port_tabs);
                        translate([-HALF_W, 0]) square([HALF_W, HALF_D]);
                    }
            // Widened upper keywell & electronics bay (z = FLOOR_T + PCB_T .. z0 + h)
            translate([0, 0, FLOOR_T + PCB_T])
                linear_extrude(height = max(0.1, z0 + h - (FLOOR_T + PCB_T)))
                    intersection() {
                        pcb_2d_left(expand = 0.85);
                        translate([-HALF_W, 0]) square([HALF_W - 4.25, 111.2]);
                    }
        }
        for (mp = MAG_POS_L)
            translate([mp[0], mp[1], z0 - 0.20])
                cylinder(r = 3.20, h = h + 0.50);
    }
}

// Keep the 0.92 mm rim clear of the rear boss. A 3.25 mm radius avoids
// coincident faces with the 3.20 mm magnet bosses (1.075 mm wall around Ø4.25 pocket)
// while preserving >= 0.29 mm TPU clamping overlap beside MAG(±106.5, 109.0).
module keycover_shelf_cutout_left() {
    translate([0, 0, TPU_SHELF_Z])
        linear_extrude(height = (SLAB_H - COVER_T) - TPU_SHELF_Z + 0.10)
            difference() {
                intersection() {
                    shell_2d_left(inset = 0.92, corner_r = 2.5);
                    translate([-HALF_W - 2, -2]) square([HALF_W + 2 - 4.25, HALF_D + 4]);
                }
                cover_2d_left();
                translate([-47.0, 110.8]) square([48.0, 4.0]);
                thumb_dip_plan_2d_left(margin = -1.5);
                for (mp = MAG_POS_L)
                    translate([mp[0], mp[1]]) circle(r = 3.25);
            }
}

module shell_magnet_pockets_left() {
    for (mp = MAG_POS_L)
        translate([mp[0], mp[1], 4.25])
            cylinder(d = 4.25, h = 1.60);
}

module cover_magnet_pockets_left() {
    // Blind pockets leave a 0.40 mm skin on the outer face.
    for (mp = MAG_POS_L)
        translate([mp[0], mp[1], -0.20])
            cylinder(d = 4.35, h = (COVER_BODY_T - 0.40) + 0.20);
}

module closure_magnets_left() {
    // The assembly view assumes 0.05 mm of bedding above the pocket floor.
    color([0.78, 0.82, 0.86])
    for (mp = MAG_POS_L)
        translate([mp[0], mp[1], 4.30])
            cylinder(d = 4.0, h = 2.0);
}

module heat_stake_pins_left() {
    // Ø1.80 mm pins in Ø2.20 mm PCB NPTH holes (+0.20 mm radial clearance, >=2 concentric 0.42 mm perimeters).
    // Limit the formed head beside c0r0 by leaving 0.55 mm above the PCB
    // there and 1.05 mm at the other five positions.
    color([0.19, 0.25, 0.31])
    for (p = REG_PINS_L) {
        compact = abs(p[0] + 116.0) < 0.1 && abs(p[1] - 108.5) < 0.1;
        translate([p[0], p[1], FLOOR_T - 0.1])
            cylinder(d = 1.80, h = compact ? 1.65 : 2.15);
    }
}

// ============================================================================
// PART 1: Left Master Shell (E73-2G4M08S1C + 302030 LiPo + USB-C + PWR/RST + Split Hinge)
// ============================================================================
module left_shell(show_internals = true) {
    color([0.19, 0.25, 0.31])
    difference() {
        union() {
            shell_slab_left(h = SLAB_H, ch = 0.70);
            for (k = LEFT_KNUCKLES)
                hinge_knuckle_solid(k[0], k[1], side_sign = -1);
            // Extend the adjacent knuckle to guard the folded cable.
            hinge_knuckle_solid(54.25, 57.10, side_sign = -1);
        }

        // Support-free open PCB tray & keyfield (including MSK12C02 & USB-C rear PCB tabs!)
        keywells_left(z0 = FLOOR_T, h = SLAB_H - FLOOR_T + 1.0, with_port_tabs = true);

        // Only the USB-C shield stakes need relief under the PCB.
        translate([-36.5, 104.8, FLOOR_T - 0.5])
            rbox(10.4, 6.8, 0.6, r = 0.8);

        // Leave a 0.85 mm floor beneath the 302030 cell.
        translate([-18.0 - 10.6, 72.4 - 16.3, 0.85])
            rbox(21.2, 32.6, 0.5, r = 1.2);

        // Recess the cover seat to z=5.70 while preserving the spine and rear wall (also clear keycluster opening cleanly above z=5.70).
        translate([0, 0, SLAB_H - COVER_T - 0.05])
            linear_extrude(height = COVER_T + 0.30)
                union() {
                    wrap_cover_2d_left(expand = 0.20, with_usbc_hood = true);
                    keycluster_cutout_2d_left();
                }
        keycover_shelf_cutout_left();
        // Allow 0.20 mm per side for the upper USB-C hood (flush with expand=0.20 cover seat & USBC_BOOT!).
        translate([USBC_HOOD_X0 - 0.20, 111.02, USBC_ZC])
            cube([(USBC_HOOD_X1 - USBC_HOOD_X0) + 0.40, USBC_HOOD_Y1 - 111.02 + 0.20, SLAB_H - USBC_ZC + 0.50]);
        // Extend the west USB-C hood pocket down to z=2.25 so left_cover's 0.69x1.53 mm solid west leg seals
        // x=[-37.60..-36.91] cleanly instead of leaving an unprintable 0.25 mm shell fin behind SW_PWR1!
        translate([USBC_HOOD_X0 - 0.20, 111.02, 2.25])
            cube([(-36.70) - (USBC_HOOD_X0 - 0.20), USBC_HOOD_Y1 - 111.02 + 0.20, USBC_ZC - 2.25 + 0.10]);
        cover_snap_ribs_left(is_pocket = true);

        // The removable cover carries the inner collar and upper half of the gasket seat.
        usbc_recess_cutout();
        usbc_boot_relief_cutout();

        // Leave the switch slot open for vertical PCB insertion. The cover forms its roof.
        stadium_y(PWR_SW_X, PWR_SW_ZC, PWR_SLOT_W, PWR_SLOT_H, PWR_SLOT_R, 112.00, HALF_D + 0.40);
        translate([PWR_SW_X - PWR_SLOT_W / 2.0, 112.00, PWR_SW_ZC])
            cube([PWR_SLOT_W, HALF_D + 0.40 - 112.00, SLAB_H - PWR_SW_ZC + 0.60]);
        // Bias the bevel west to retain the 1.25 mm septum between ports.
        render() intersection() {
            hull() {
                union() {
                    stadium_y(PWR_SW_X, PWR_SW_ZC, PWR_SLOT_W, PWR_SLOT_H, PWR_SLOT_R, 112.42, 112.48);
                    translate([PWR_SW_X - PWR_SLOT_W / 2.0, 112.42, PWR_SW_ZC])
                        cube([PWR_SLOT_W, 0.06, 2.50]);
                }
                union() {
                    stadium_y(PWR_SW_X - 0.50, PWR_SW_ZC, 6.50, 3.70, 1.35, HALF_D - 0.02, HALF_D + 0.40);
                    translate([PWR_SW_X - 0.50 - 3.25, HALF_D - 0.02, PWR_SW_ZC])
                        cube([6.50, 0.42, 2.50]);
                }
            }
            translate([PWR_SW_X - 4.50, 0, 0])
            rotate([90, 0, 90])
            linear_extrude(height = 9.00)
                polygon([
                    [112.00,        0.00],
                    [HALF_D + 0.50, 0.00],
                    [HALF_D + 0.50, 5.50],
                    [112.42,        4.42],
                    [112.00,        4.42]
                ]);
        }

        // Open the FFC tunnel between the inner knuckle cheeks.
        translate([-7.2, FFC_Y - FFC_CH_W/2, FFC_Z_BOT])
            cube([7.5, FFC_CH_W, SLAB_H - FFC_Z_BOT + 0.5]);

        // Relief pockets for Right half's interleaving hinge knuckles + inner knuckle cheek [40.90..43.75]
        for (k = RIGHT_KNUCKLES)
            hinge_knuckle_relief(k[0], k[1]);
        hinge_knuckle_relief(40.90, 43.75);

        // Stop the bores 0.80 mm short of the FFC chamber. Overlap each outer flare past its nominal Ø2.00 point to avoid a neck pinch.
        translate([0, 4.02, SLAB_H]) rotate([90, 0, 0]) cylinder(d = 2.56, h = 5.02);
        hinge_pin_capture_cbore(4.00, 5.10, outer_at_y0 = true);
        hinge_pin_bore(4.85, 40.2);
        hinge_pin_bore(57.8, 107.45);
        hinge_pin_capture_cbore(107.25, 108.50, outer_at_y0 = false);
        translate([0, HALF_D + 1.0, SLAB_H]) rotate([90, 0, 0]) cylinder(d = 2.56, h = HALF_D + 1.0 - 108.48);

        // Recess the rim beneath t0..t4.
        front_thumb_dip_left();

        shell_magnet_pockets_left();
        drain_slots_left();
    }

    heat_stake_pins_left();

    if (show_internals) {
        // Left 1.0 mm FR-4 PCB (matte-black soldermask; exact match to Ergogen outline incl. magnet notches, PWR/USB tabs & 32.6 mm LiPo cutout)
        color([0.10, 0.11, 0.13])
        translate([0, 0, FLOOR_T])
        linear_extrude(height = PCB_T)
            difference() {
                pcb_2d_left(expand = 0, include_port_tabs = true, include_mag_notches = true);
                translate([-18.0 - 10.6, 72.4 - 16.3])
                    offset(r = 1.2) offset(r = -1.2) square([21.2, 32.6]);
            }

        at_keys_left()
            pg1316_cap_local(FLOOR_T + PCB_T);

        // Ebyte E73-2G4M08S1C nRF52840 module (13.0 x 18.0 x 3.00 +/- 0.1 mm datasheet) at (-14.8, 99.5), antenna UP at rear!
        color([0.74, 0.77, 0.81])
            translate([-14.8 - 6.5, 99.5 - 7.0, FLOOR_T + PCB_T])
                cube([13.0, 14.0, 3.0]);
        color([0.16, 0.20, 0.24])
            translate([-14.8 - 6.5, 99.5 + 7.0, FLOOR_T + PCB_T])
                cube([13.0, 4.0, 1.8]);

        // HRO TYPE-C-31-M-12 16-pin USB-C receptacle (real STEP 8.94 x 7.30 x 3.20 mm, r = 1.00 mm stadium, hollow mouth + center tongue) at (-31.3, 109.0)
        usbc_receptacle_visual();

        // Protected 302030 LiPo Pouch (20 x 32 x 3.0 mm, ~150-180 mAh; fits 32.6 mm bay w/ 0.30 mm/end clr & 5.025 mm J_BAT1 wire room!)
        color([0.82, 0.85, 0.88])
            translate([-18.0 - 10.0, 72.4 - 16.0, 0.90])
                rbox(20.0, 32.0, 3.0, r = 1.5);

        // JST-SH SM02B-SRSS-TB SMD battery connector (4.0 x 4.25 x 2.95 mm) at (-21.5, 47.2)
        color([0.94, 0.92, 0.86])
            translate([-21.5 - 2.0, 47.2 - 2.125, FLOOR_T + PCB_T])
                cube([4.0, 4.25, 2.95]);

        // TI DRV5032FADBZR micropower Hall-effect fold sensor at (-30.5, 51.0)
        color([0.16, 0.42, 0.72])
            translate([-30.5 - 1.45, 51.0 - 1.2, FLOOR_T + PCB_T])
                cube([2.9, 2.4, 1.1]);

        // Power slide switch (Shou Han MSK12C02, real STEP 6.7 x 2.8 x 1.50 mm + white actuator knob) at (-41.8, 110.2) -> tip flush at y = 113.05 mm!
        color([0.16, 0.16, 0.18])
            translate([-41.8 - 3.35, 110.2 - 1.4, FLOOR_T + PCB_T])
                cube([6.7, 2.8, 1.35]);
        color([0.76, 0.78, 0.82])
            translate([-41.8 - 3.35, 110.2 - 1.35, FLOOR_T + PCB_T + 1.30])
                cube([6.7, 2.7, 0.20]);
        color([0.92, 0.92, 0.94])
            translate([-41.8 - 1.45, 111.6, FLOOR_T + PCB_T + 0.50])
                cube([1.3, 1.45, 0.95]);

        // XKB TS-1187A-B-A-B low-profile SMD reset button (5.1 x 5.1 x 1.5 mm) at (-41.5, 101.6)
        color([0.78, 0.22, 0.20])
            translate([-41.5 - 2.55, 101.6 - 2.55, FLOOR_T + PCB_T])
                cube([5.1, 5.1, 1.5]);

        // Left 14-pin 0.5 mm JUSHUO AFC07-S14FCC-00 FFC ZIF connector (C38179) at (-12.755, 49.0), closed body 5.20 x 12.60 x 2.00 mm (mouth x=-8.975)
        color([0.92, 0.90, 0.84])
            translate([-14.175, FFC_Y - 6.30, FLOOR_T + PCB_T])
                cube([5.20, 12.60, 2.00]);

        closure_magnets_left();
    }
}

// ============================================================================
// PART 2: Right Shell (Direct FFC Matrix + Split Hinge)
// ============================================================================
module right_shell(show_internals = true) {
    color([0.19, 0.25, 0.31])
    difference() {
        union() {
            mirror([1, 0, 0])
                shell_slab_left(h = SLAB_H, ch = 0.70);
            for (k = RIGHT_KNUCKLES)
                hinge_knuckle_solid(k[0], k[1], side_sign = +1);
            // Guard the other end of the FFC chamber.
            hinge_knuckle_solid(40.90, 43.75, side_sign = +1);
        }

        mirror([1, 0, 0])
            keywells_left(z0 = FLOOR_T, h = SLAB_H - FLOOR_T + 1.0, with_port_tabs = false);

        // The right cover seat has no port hoods (also clear keycluster opening cleanly above z=5.70).
        translate([0, 0, SLAB_H - COVER_T - 0.05])
            mirror([1, 0, 0])
            linear_extrude(height = COVER_T + 0.30)
                union() {
                    wrap_cover_2d_left(expand = 0.20, with_usbc_hood = false);
                    keycluster_cutout_2d_left();
                }
        mirror([1, 0, 0])
            keycover_shelf_cutout_left();
        mirror([1, 0, 0])
            cover_snap_ribs_left(is_pocket = true);

        // Enclosed smooth FFC flex tunnel across Right spine (matches Left 1:1!)
        translate([-0.3, FFC_Y - FFC_CH_W/2, FFC_Z_BOT])
            cube([7.5, FFC_CH_W, SLAB_H - FFC_Z_BOT + 0.5]);

        // Relief pockets for Left half's interleaving hinge knuckles + inner knuckle cheek [54.25..57.10]
        for (k = LEFT_KNUCKLES)
            hinge_knuckle_relief(k[0], k[1]);
        hinge_knuckle_relief(54.25, 57.10);

        // Stop the bores 0.80 mm short of the FFC chamber. Overlap each outer flare past its nominal Ø2.00 point to avoid a neck pinch.
        translate([0, 4.02, SLAB_H]) rotate([90, 0, 0]) cylinder(d = 2.56, h = 5.02);
        hinge_pin_capture_cbore(4.00, 5.10, outer_at_y0 = true);
        hinge_pin_bore(4.85, 40.2);
        hinge_pin_bore(57.8, 107.45);
        hinge_pin_capture_cbore(107.25, 108.50, outer_at_y0 = false);
        translate([0, HALF_D + 1.0, SLAB_H]) rotate([90, 0, 0]) cylinder(d = 2.56, h = HALF_D + 1.0 - 108.48);

        // Recess the rim beneath t0..t4.
        mirror([1, 0, 0])
            front_thumb_dip_left();

        mirror([1, 0, 0])
            shell_magnet_pockets_left();
        mirror([1, 0, 0])
            drain_slots_left();
    }

    // Support the cover through the right PCB cutout with 0.05 mm nominal clearance.
    color([0.19, 0.25, 0.31]) {
        translate([22.5 - 1.3, 53.0, FLOOR_T - 0.1])
            cube([2.6, 4.0, SLAB_H - COVER_T - 0.05 - (FLOOR_T - 0.1)]);
        translate([22.5 - 1.3, 85.5, FLOOR_T - 0.1])
            cube([2.6, 4.0, SLAB_H - COVER_T - 0.05 - (FLOOR_T - 0.1)]);
    }

    mirror([1, 0, 0])
        heat_stake_pins_left();

    if (show_internals) {
        // Right 1.0 mm FR-4 PCB (matte-black soldermask; exact match to Ergogen outline incl. magnet notches & internal cutout)
        color([0.10, 0.11, 0.13])
        translate([0, 0, FLOOR_T])
        linear_extrude(height = PCB_T)
            difference() {
                mirror([1, 0, 0]) pcb_2d_left(expand = 0, include_mag_notches = true);
                translate([22.5 - 4.5, 71.0 - 20.0])
                    offset(r = 1.0) offset(r = -1.0) square([9.0, 40.0]);
            }

        mirror([1, 0, 0])
            at_keys_left()
                pg1316_cap_local(FLOOR_T + PCB_T);

        // Passive right half: 4x Extra User-Programmable TS-1187A Tactile Push Buttons on Right Center Wedge (no I2C expander)
        color([0.78, 0.22, 0.20])
        for (bp = AUX_BTNS_R)
            translate([bp[0] - 2.55, bp[1] - 2.55, FLOOR_T + PCB_T])
                cube([5.1, 5.1, 1.5]);

        // Right 14-pin 0.5 mm JUSHUO AFC07-S14FCC-00 FFC ZIF connector (C38179) at (+12.755, 45.0), closed body 5.20 x 12.60 x 2.00 mm (mouth x=+8.975)
        color([0.92, 0.90, 0.84])
            translate([8.975, FFC_Y - 6.30, FLOOR_T + PCB_T])
                cube([5.20, 12.60, 2.00]);

        mirror([1, 0, 0])
            closure_magnets_left();
    }
}

// ============================================================================
// Wrap-around covers
// The gasket follows the opposed spine and rear walls. The clamp holds
// the TPU skirt against the shell shelf around the rest of the keywell.
// ============================================================================
module wrap_cover_tpu_clamp_wedge_left() {
    // Cut the four steps from one solid to avoid seams between stacked rings.
    step = 0.14;
    cut_overlap = 0.08;
    difference() {
        translate([0, 0, -0.55])
            linear_extrude(height = 0.60)
                difference() {
                    intersection() {
                        shell_2d_left(inset = 1.00, corner_r = 2.5);
                        keycluster_cutout_2d_left(clr_extra = 1.05);
                        translate([-HALF_W - 2, -2]) square([HALF_W + 2 - 4.35, HALF_D + 4]);
                    }
                    cover_2d_left(expand = -0.75);
                    thumb_dip_plan_2d_left(margin = -1.65, depth = 10.20);
                    for (mp = MAG_POS_L)
                        translate([mp[0], mp[1]]) circle(r = 3.40, $fn = 36);
                }
        // Match each vertical step with a radial step, starting 0.04 mm beyond the slip gap.
        for (i = [0 : 3]) {
            dz0 = i * step;
            dz1 = (i == 3) ? 0.62 : (i + 1) * step;
            translate([0, 0, -dz1])
                linear_extrude(height = (dz1 - dz0) + cut_overlap)
                    keycluster_cutout_2d_left(clr_extra = 0.04 + i * step);
        }
    }
}

module gasket_keyway_pocket_45(cx, cy, depth_in = 0.35, w_tan = 1.20, on_spine = true) {
    // Taper the pocket down to z=-0.020 to cut through the cover edge.
    r_k = 0.25;
    if (on_spine) {
        // Spine wall at x = -4.20 -> keyway extends inward to x = -4.20 - depth_in = -4.55!
        translate([0, 0, 0.400])
            linear_extrude(height = 0.400)
                offset(r = r_k, $fn = 16) offset(r = -r_k, $fn = 16)
                    translate([-4.20 - depth_in, cy - w_tan / 2.0])
                        square([depth_in + 0.60, w_tan]);
        hull() {
            translate([0, 0, 0.398])
                linear_extrude(height = 0.002)
                    offset(r = r_k, $fn = 16) offset(r = -r_k, $fn = 16)
                        translate([-4.20 - depth_in, cy - w_tan / 2.0])
                            square([depth_in + 0.60, w_tan]);
            // Exit strictly outside cover edge (-3.76 > -3.80) at z_local = -0.020 -> 0 coplanar seam degenerates & <= 45 deg!
            translate([-4.20 - depth_in + 0.42, cy - 0.18, -0.020])
                cube([0.60, 0.36, 0.002]);
        }
    } else {
        // Rear wall at y = 110.80 -> keyway extends inward to y = 110.80 - depth_in = 110.45!
        translate([0, 0, 0.400])
            linear_extrude(height = 0.400)
                offset(r = r_k, $fn = 16) offset(r = -r_k, $fn = 16)
                    translate([cx - w_tan / 2.0, 110.80 - depth_in])
                        square([w_tan, depth_in + 0.60]);
        hull() {
            translate([0, 0, 0.398])
                linear_extrude(height = 0.002)
                    offset(r = r_k, $fn = 16) offset(r = -r_k, $fn = 16)
                        translate([cx - w_tan / 2.0, 110.80 - depth_in])
                            square([w_tan, depth_in + 0.60]);
            translate([cx - 0.18, 110.80 - depth_in + 0.42, -0.020])
                cube([0.36, 0.60, 0.002]);
        }
    }
}

// 2D plan mask scoping the side gasket groove STRICTLY to shell-opposed spine & rear electronics walls
// (trim_end shrinks closed groove ends by trim_end to form 45-deg self-supporting end ramps!)
module gasket_opposed_span_2d_left(is_left = true, trim_end = 0.0) {
    x_rear_end = is_left ? -25.00 : -46.40;
    union() {
        // 1. Lower spine shell-opposed span (y = 0.80..43.20; x >= -4.40 strictly clear of t6 keywell cutout at x <= -5.40!)
        translate([-4.40, 0.80 + trim_end])
            square([1.90, (43.20 - 0.80) - 2 * trim_end]);
        // 2. Upper spine + rear electronics shell-opposed L-span (ZERO cut into USB-C hood x <= -25.00 on Left!)
        translate([-4.40, 54.80 + trim_end])
            square([1.90, 113.50 - (54.80 + trim_end)]);
        translate([x_rear_end + trim_end, 110.60])
            square([-2.50 - (x_rear_end + trim_end), 2.90]);
    }
}

module cover_gasket_groove_cutout_left(is_left = true) {
    // Follows wrap_cover_2d_left concentrically around the r=0.35 corner at (-3.80, 111.20) -> 0 non-manifold edges & 0 degenerates!
    // 1. Upper straight vertical gasket pocket: z_local = 0.400..0.800 (z_world = 6.150..6.550 -> 0.40 mm grid-snapped, 0.000 mm^3 lower-ramp intrusion!)
    translate([0, 0, 0.400])
        linear_extrude(height = 0.400)
            intersection() {
                difference() {
                    wrap_cover_2d_left(expand = +0.50, with_usbc_hood = is_left);
                    wrap_cover_2d_left(expand = -0.40, with_usbc_hood = is_left);
                }
                gasket_opposed_span_2d_left(is_left = is_left, trim_end = 0.0);
            }
    // 2. Lower exact 45-deg self-supporting shelf ramp: z_local = -0.020..0.400 (stops STRICTLY at z_local = 0.4000 -> 0.000000 mm^3 intrusion into z>=6.15!)
    for (i = [0 : 3]) {
        z0_s = (i == 0) ? -0.020 : i * 0.100;
        z1_s = (i == 3) ? 0.400 : (i + 1) * 0.100 + 0.005;
        d_in = (i + 1) * 0.100;       // 0.10, 0.20, 0.30, 0.40 mm depth (exact 45 deg!)
        t_end = (3 - i) * 0.100;      // 0.30, 0.20, 0.10, 0.00 mm end taper (exact 45 deg!)
        translate([0, 0, z0_s])
            linear_extrude(height = z1_s - z0_s)
                intersection() {
                    difference() {
                        wrap_cover_2d_left(expand = +0.50, with_usbc_hood = is_left);
                        wrap_cover_2d_left(expand = -d_in, with_usbc_hood = is_left);
                    }
                    gasket_opposed_span_2d_left(is_left = is_left, trim_end = t_end);
                }
    }
    // 3. Captive rounded keyway retention pockets along lower spine, upper spine, and rear wall!
    for (ky = [4.0, 20.0, 40.0, 58.0, 78.0, 103.0])
        gasket_keyway_pocket_45(-4.20, ky, on_spine = true);
    for (kx = is_left ? [-13.5, -20.0] : [-14.5, -28.0, -42.5])
        gasket_keyway_pocket_45(kx, 110.80, on_spine = false);
}

module wrap_cover_body_left(fill_usbc_bridge = false) {
    // Keep the bezel at full deck thickness outside the gasket groove.
    z_top = COVER_BODY_T; // 1.00 mm
    union() {
        difference() {
            linear_extrude(height = z_top)
                wrap_cover_2d_left(expand = 0.00, with_usbc_hood = fill_usbc_bridge);
            cover_gasket_groove_cutout_left(is_left = fill_usbc_bridge);
        }
        // 45-deg under-cover TPU keycover clamping wedge around BOTH wells (incl. both sides of the alpha-thumb divider bar!)
        wrap_cover_tpu_clamp_wedge_left();
        // Option C Hybrid: Overlapping rigid PETG corner clamping baffles at t0-West & t4-East thumb-dip ramps!
        // Cut stepped 45-deg reliefs from one solid prism (inset 0.01 mm from wrap_cover_2d_left -> 0 coplanar degenerates!)
        // Prints 45-deg upward when cover is inverted (0 overhangs!) to trap both tapered ends of the front TPU bead from above.
        difference() {
            translate([0, 0, -0.70])
                linear_extrude(height = 0.73)
                    difference() {
                        intersection() {
                            pcb_2d_left(expand = 0.64);
                            keycluster_cutout_2d_left(clr_extra = 8.50);
                            translate([-HALF_W - 2, -2]) square([HALF_W + 2 - 4.35, 36.0]);
                            thumb_dip_plan_2d_left(margin = -3.4, depth = 9.20);
                        }
                        thumb_dip_plan_2d_left(margin = -0.55, depth = 9.60);
                        keycluster_cutout_2d_left(clr_extra = 0.05);
                        cover_2d_left(expand = -0.75);
                        for (mp = MAG_POS_L)
                            translate([mp[0], mp[1]]) circle(r = 3.40, $fn = 36);
                    }
            for (i = [1 : 4]) {
                dz0 = i * 0.14;
                dz1 = (i == 4) ? 0.76 : (i + 1) * 0.14;
                translate([0, 0, -dz1])
                    linear_extrude(height = (dz1 - dz0) + 0.08)
                        union() {
                            keycluster_cutout_2d_left(clr_extra = 0.05 + i * 0.14);
                            thumb_dip_plan_2d_left(margin = -0.55 - i * 0.14, depth = 9.80);
                        }
            }
        }

        if (fill_usbc_bridge) {
            // Local -0.25 mm underside backing pads under debossed "RST" & "I"/"O" labels (z_local = -0.25..0.05 -> full 1.25 mm total,
            // 0.90 mm solid PETG behind 0.35 mm deboss! Clears SW_RST1 by +1.90 mm, SW_PWR1 by +1.60 mm, & J_USB1 by >= 1.15 mm!)
            // Straight vertical prism (0-deg negative overhang inverted -> ZERO overhang walls, ZERO degenerate hull edges!)
            translate([-34.0, 101.6, -AUX_PIP_RECESS])
                linear_extrude(height = AUX_PIP_RECESS + 0.06) rrect_2d(11.0, 4.8, r = 0.60);
            translate([-41.8, 108.2, -AUX_PIP_RECESS])
                linear_extrude(height = AUX_PIP_RECESS + 0.06) rrect_2d(7.4, 3.6, r = 0.50);
            // 1. Upper split USB-C stadium hood (y = 111.02..112.55, z_world = 3.78..5.75 -> z_local = -1.97..0.05)
            //    + West lower sealing leg down to z_world = 2.25 (0.69 x 1.53 mm solid PETG wall, 0-deg vertical inverted -> ZERO overhangs!)
            intersection() {
                translate([0, 0, -(SLAB_H - COVER_T) + USBC_ZC + 0.03])
                    linear_extrude(height = (SLAB_H - COVER_T) - USBC_ZC + 0.02)
                        wrap_cover_2d_left(expand = 0.00, with_usbc_hood = true);
                translate([USBC_HOOD_X0 - 0.1, 111.02, -(SLAB_H - COVER_T) + USBC_ZC])
                    cube([(USBC_HOOD_X1 - USBC_HOOD_X0) + 0.2, USBC_HOOD_Y1 - 111.02 + 0.1, (SLAB_H - COVER_T) - USBC_ZC + 0.15]);
            }
            intersection() {
                translate([0, 0, -(SLAB_H - COVER_T) + 2.25])
                    linear_extrude(height = (USBC_ZC + 0.05) - 2.25)
                        wrap_cover_2d_left(expand = 0.00, with_usbc_hood = true);
                translate([USBC_HOOD_X0 - 0.1, 111.02, -(SLAB_H - COVER_T) + 2.25])
                    cube([(-36.85) - (USBC_HOOD_X0 - 0.1), USBC_HOOD_Y1 - 111.02 + 0.1, (USBC_ZC + 0.05) - 2.25]);
            }
            // 2. Lower tight inner USB-C collar side legs (y = 111.02..111.82, z_world = 2.25..3.80 -> z_local = -3.50..-1.95)
            //    Drops straight vertically onto seated C165948 barrel (+0.23 mm radial/side clr, +0.15 mm above z=2.10 FR-4 PCB)
            //    while staying strictly +0.10 mm clear inside left_shell's rounded usbc_tab drop-in pocket (0.000 mm^3 shell overlap!)
            intersection() {
                translate([-37.35, 111.02, -(SLAB_H - COVER_T) + 2.25])
                    cube([-25.60 - (-37.35), 111.82 - 111.02, (USBC_ZC + 0.05) - 2.25]);
                translate([0, 0, -(SLAB_H - COVER_T) + 2.20])
                    linear_extrude(height = 1.70)
                        pcb_2d_left(expand = 0.15, include_port_tabs = true);
            }
            // 3. SW_PWR1 pill-throat roof tongue (x = [-44.10..-39.50], y = [111.85..113.00], z_world = 4.42..5.75 -> z_local = -1.33..0.05)
            //    Closes left_shell's open-top U-slot at z = 4.42 mm (+0.52 mm above 3.90 mm SW_PWR1 body, +0.92 mm above knob, +0.06 mm above TPU port plug!)
            //    Clipped strictly inside wrap_cover_2d_left(expand=0) -> ZERO micro overhang wall moves at z_local=0!
            intersection() {
                translate([0, 0, -(SLAB_H - COVER_T) + 4.40])
                    linear_extrude(height = (SLAB_H - COVER_T) - 4.40 + 0.08)
                        intersection() {
                            wrap_cover_2d_left(expand = 0.00, with_usbc_hood = true);
                            translate([PWR_HOOD_X0 - 0.1, 111.40])
                                square([(PWR_HOOD_X1 - PWR_HOOD_X0) + 0.2, HALF_D - 111.40 + 0.2]);
                        }
                translate([PWR_HOOD_X0 - 0.10, 0, -(SLAB_H - COVER_T)])
                    rotate([90, 0, 90])
                        linear_extrude(height = (PWR_HOOD_X1 - PWR_HOOD_X0) + 0.20)
                            polygon([
                                [111.85, 4.42],
                                [112.52, 4.42],
                                [HALF_D + 0.10, 4.90],
                                [HALF_D + 0.10, SLAB_H - COVER_T + 0.12],
                                [111.85, SLAB_H - COVER_T + 0.12]
                            ]);
            }
        }
    }
}

module left_elec_cover() {
    color([0.14, 0.19, 0.25])
    difference() {
        union() {
            wrap_cover_body_left(fill_usbc_bridge = true);
            // 9x 2.85 mm cantilevered snap-fit tabs (4x spine/rear electronics + 5x outer perimeter!) strictly BELOW TPU gasket groove!
            cover_snap_ribs_left(is_pocket = false);
            // Stop the support pillars 0.15 mm above the nominal PCB surface.
            for (sp = [[-26.5, 51.0], [-31.0, 68.0], [-23.5, 108.5]])
                translate([sp[0], sp[1], -3.50])
                    cylinder(d = 2.40, h = 3.70);
            // Integral downward electronics-bay spill-dam skirt strictly INSIDE the electronics wedge (expand = -1.55..-0.80)
            // Locally notched >= 0.60 mm clear of SW_RST1, U_MCU1, J_USB1, SW_PWR1, J_FFC_L1, 302030 LiPo & power passives!
            difference() {
                cover_spill_dam_skirt_left(outer_off = -0.80, wall_t = 0.75, h_dam = 3.50);
                // Clear shell spine ledge & rear shell wall ledge cleanly past inner skirt face
                translate([ -5.8,  40.0, -3.7]) cube([ 2.8, 73.0, 4.10]);
                translate([-47.8, 109.0, -3.7]) cube([45.3,  3.0, 4.10]);
                // Clear J_USB1 (-31.3) & SW_PWR1 (-41.8) rear openings
                translate([-37.5, 104.0, -3.7]) cube([12.4,  8.0, 4.10]);
                translate([-47.6, 106.5, -3.7]) cube([11.5,  5.5, 4.10]);
                // Clear SW_RST1 (-41.5, 101.6; pads to x=-45.0, top z=3.60) & R_CC1/R_LED1/D_CHG1 below z_world=4.40 (>= 0.80 mm Z clr!)
                translate([-47.6,  96.5, -3.7]) cube([14.5,  9.5, 2.35]);
                // Clear 302030 LiPo rear-left corner, C_BAT1/D_PWR1/C_CHG1/U_CHG1, D_CHG1 light-pipe seat (-31.3, 97.8) & U_MCU1 cleanly to cover ceiling (z_world=5.75 -> +0.55 mm max E73 clr!)
                translate([-33.0,  82.0, -3.7]) cube([ 7.0, 17.5, 3.80]);
                // Clear hooded J_FFC_L1 (-12.755, 49.0; closed body x=[-14.175..-8.975], open latch -7.725) & LiPo front corner cleanly to cover ceiling!
                translate([-17.4,  41.2, -3.7]) cube([14.6, 16.5, 3.80]);
                // Clear J_BAT1 (x=-23.5..-19.5, y=45.08..49.33, top z=5.05) cleanly to cover ceiling (>= 0.70 mm clearance!)
                translate([-24.5,  41.2, -3.7]) cube([ 6.0,  9.5, 3.80]);
                // Clear C_LDO1/2, U_HALL1, TP_HALL, Q_PWR1, R_BAT1/2 & C_DIV1 below z_world=3.90 (>= 0.70 mm clearance!)
                translate([-35.6,  41.2, -3.7]) cube([19.5, 25.8, 1.85]);
            }
        }
        cover_magnet_pockets_left();
        // Pinhole access over XKB TS-1187A-B-A-B Reset switch at (-41.5, 101.6)
        translate([-41.5, 101.6, -0.4])
            cylinder(d = 2.6, h = COVER_T + 0.6);
        // 0.35 mm deep debossed "RST" label directly beside SW_RST1 pinhole (0.90 mm solid cover behind via local pad!)
        rst_label_deboss_left();
        // 0.35 mm deep debossed "I" (ON, x=-44.05) / "O" (OFF, x=-39.55) directly above SW_PWR1 throws (0.90 mm solid backing via local pad!)
        pwr_io_labels_deboss_left();
        // Charge status LED stepped light-pipe hole over D_CHG1 (KT-0603R) at (-31.3, 97.8)
        // Ø1.80 mm press-fit bore for flush 1.75 mm clear PETG filament stub + Ø2.20 x 0.35 mm underside seat!
        translate([-31.3, 97.8, -0.4])
            cylinder(d = 1.80, h = COVER_T + 0.6);
        translate([-31.3, 97.8, -0.1])
            cylinder(d = 2.20, h = 0.45);
        // Solid 1.00 mm cover roof over HRO TYPE-C-31-M-12 main body (y<=111.02, z_world=5.35 STEP / 5.36 max -> +0.40 mm pry-arrest gap!)
        // + Upper split half (z_world >= 3.77 mm) of the tight stadium collar (+0.23 mm radial) & stepped/chamfered TPU gasket recess!
        translate([0, 0, -(SLAB_H - COVER_T)]) {
            usbc_inner_collar_cutout();
            usbc_recess_cutout();
        }
    }
}

module cover_body_right_pip() {
    // Thicken the deck under the bellows anchors to 1.45 mm.
    // The 0.60 mm dovetails leave a 0.85 mm PETG roof.
    d_pad = AUX_PIP_PAD_DROP; // 0.45 mm
    union() {
        mirror([1, 0, 0])
            wrap_cover_body_left(fill_usbc_bridge = false);
        // Full 1.45 mm thick SW_AUX1..3 & SW_AUX4 anchor deck underside pad (z_local = -0.45..0.05 -> z_stl = 0.95..1.45 mm, exact 45-deg bevel -> 0 overhangs!)
        hull() {
            translate([11.95, 74.00, 0.00])
                linear_extrude(height = 0.05)
                    rrect_2d(13.50 + 2 * d_pad, 35.60 + 2 * d_pad, r = 1.00 + d_pad);
            translate([11.95, 74.00, -d_pad])
                linear_extrude(height = 0.02)
                    rrect_2d(13.50, 35.60, r = 1.00);
        }
        hull() {
            translate([35.00, 104.60, 0.00])
                linear_extrude(height = 0.05)
                    rrect_2d(15.20 + 2 * d_pad, 10.60 + 2 * d_pad, r = 1.40 + d_pad);
            translate([35.00, 104.60, -d_pad])
                linear_extrude(height = 0.02)
                    rrect_2d(15.20, 10.60, r = 1.40);
        }
        // Circular underside landing boss under SW_AUX4 bellows outer rim (keeps 100% solid PETG support under circular bellows rim!)
        hull() {
            translate([35.0, 103.0, 0.00])
                cylinder(r = AUX_TPU_BEL_R_OUT + AUX_TPU_BEL_W / 2.0 + 0.08 + d_pad, h = 0.05, $fn = 48);
            translate([35.0, 103.0, -d_pad])
                cylinder(r = AUX_TPU_BEL_R_OUT + AUX_TPU_BEL_W / 2.0 + 0.08, h = 0.02, $fn = 48);
        }
    }
}

module right_elec_cover() {
    z_top      = COVER_BODY_T; // 1.00 mm (z_world_top = 6.75 mm planar grid-snapped 5x0.20 Cura deck!)
    h_hall_bot = (AUX_BTN_MODE == "pip") ? -1.65 : -1.45; // PIP: 2.25 mm pocket (>=2.20 mm for 2.0 mm magnet, z_stl=2.65 exact); hat: -1.45!
    union() {
        color([0.14, 0.19, 0.25])
        difference() {
            union() {
                if (AUX_BTN_MODE == "pip") {
                    cover_body_right_pip();
                } else {
                    mirror([1, 0, 0])
                        wrap_cover_body_left(fill_usbc_bridge = false);
                }
                mirror([1, 0, 0]) {
                    // 9x 45-deg self-supporting downward snap-fit retention ribs (4x spine/rear + 5x outer perimeter!)
                    cover_snap_ribs_left(is_pocket = false);
                    // Integral downward electronics-bay spill-dam skirt strictly INSIDE the electronics wedge (expand = -1.55..-0.80)
                    difference() {
                        cover_spill_dam_skirt_left(outer_off = -0.80, wall_t = 0.75, h_dam = 3.50);
                        // Clear shell spine ledge & rear shell ledge cleanly past inner skirt face
                        translate([ -5.8,  40.0, -3.7]) cube([ 2.8, 73.0, 4.10]);
                        translate([-47.5, 107.5, -3.7]) cube([45.0,  4.5, 4.10]);
                        // Clear hooded J_FFC_R1 (+12.755, 49.0; closed body x=[8.975..14.175], open latch 7.725) cleanly!
                        translate([-17.4,  41.2, -3.7]) cube([14.6, 16.5, 3.80]);
                        // Clear SW_AUX4 (mirrored at -35.0, 103.0; pads to -38.5, top z=3.60) & D_AUX4 (-35.0, 98.0; top z=2.87) below z_world=4.30 (+1.43 mm Z clr!)
                        translate([-47.0,  96.5, -3.7]) cube([14.0, 10.0, 2.25]);
                        // Clear Right cover Hall magnet boss at (-30.5, 51.0) cleanly from south corner
                        translate([-35.6,  41.2, -3.7]) cube([ 3.5, 14.0, 4.10]);
                    }
                }
                // Downward 45-deg self-supporting circular PETG guide collars around PIP SW_AUX1..4 (z_stl=1.45..2.18, >=0.26 mm XY clearance!)
                if (AUX_BTN_MODE == "pip") {
                    for (b = AUX_BTNS_R)
                        aux_pip_guide_collar(b[0], b[1]);
                }
                // Dedicated Hall-effect trigger magnet boss on Right cover ONLY at (+30.5, 51.0)
                // Exact 180-deg folded mirror over Left U_HALL1 (-30.5, 51.0).
                translate([30.5, 51.0, h_hall_bot])
                    cylinder(d = 6.0, h = z_top - h_hall_bot);
            }
            mirror([1, 0, 0])
                cover_magnet_pockets_left();
            // Underside 4x2 mm N52 Hall magnet pocket (0.40 mm solid smooth top skin -> support-free printed top-down, 2.25 mm deep in PIP / 2.05 mm in hat!)
            translate([30.5, 51.0, h_hall_bot - 0.10])
                cylinder(d = 4.25, h = (z_top - 0.40) - (h_hall_bot - 0.10));
            // 4x SW_AUX1..4 apertures (circular straight+funnel+throat in pip mode; rectangular in hat mode!)
            for (b = AUX_BTNS_R)
                aux_button_aperture(b[0], b[1]);
            // Cover-border 45-deg internal CAD dovetail anchor cavities (z_stl=0.85..1.45 -> 0.85 mm solid exterior PETG roof; +2 um wall anti-sliver clr!)
            if (AUX_BTN_MODE == "pip")
                aux_cover_dovetails_3d(extend_bot = 0.02, clr_r = 2 * AUX_TPU_MATE_CLR, clr_z = 2 * AUX_TPU_MATE_CLR);
        }
        // Print-in-Place (AUX_BTN_MODE = "pip", default) recessed circular SW_AUX1..4 buttons co-located inside apertures (0 overhangs, 0 bridges!)
        if (AUX_BTN_MODE == "pip") {
            color([0.26, 0.64, 0.74])
            for (b = AUX_BTNS_R)
                translate([b[0], b[1], 0])
                    aux_button_pip(idx = b[2]);
        }
    }
}

// ============================================================================
// PART 6-10: Printable Flexible TPU Waterproofing Kit (Gaskets, Port Plug, Under-Cover TPU Keycovers)
// ============================================================================
module tpu_gasket_left(is_left = true) {
    // Shell-opposed captive 95A TPU perimeter sealing strips (grid-snapped 0.40 mm tall = 2x 0.20 mm layers, printed 100% flat on z=0!)
    // Seated at z_world = 6.15..6.55 mm on BOTH Left & Right wrap-around covers (+0.200 mm clear above USB-C gasket z <= 5.950 mm, 0.000 mm^3 lower-ramp intrusion!):
    //   - Scoped 100% to shell-opposed spine & rear electronics walls (0% exposed floating bezel/keywell spans; clamped TPU keycover skirt seals the keywell!):
    //       1. Lower spine strip (y = 0.90..43.10, x = -4.24..-3.52 -> 0.72 mm printable width!)
    //       2. Upper spine + rear electronics L-strip (y = 54.90..111.48 + rear y = 110.76..111.48 to x = -24.90 Left / -46.30 Right!)
    //   - Captive inner press-fit interference: -0.04 mm onto cover groove (-4.20 / 110.80) + rounded captive retention lugs (-0.35 mm extra into 45-deg cover keyways!)
    //   - Outer radial wiper-lip compression: +0.08 mm against mating lower-shell walls (-3.60 spine / 111.40 rear -> 100% actively compressed!)
    x_rear_end = is_left ? -24.90 : -46.30;
    r_k = 0.25;
    color([0.10, 0.65, 0.72])
    linear_extrude(height = 0.40) {
        union() {
            // Strip 1: Lower spine shell-opposed sealing strip (y = 0.90..43.10, x = -4.24..-3.52) + 3 captive retention lugs!
            translate([-4.24, 0.90])
                square([0.72, 42.20]);
            for (ky = [4.0, 20.0, 40.0])
                offset(r = r_k, $fn = 16) offset(r = -r_k, $fn = 16)
                    translate([-4.58, ky - 0.62])
                        square([0.55, 1.24]);

            // Strip 2: Upper spine + rear electronics shell-opposed L-strip + captive retention lugs!
            union() {
                translate([-4.24, 54.90])
                    square([0.72, 111.48 - 54.90]);
                translate([x_rear_end, 110.76])
                    square([-3.52 - x_rear_end, 0.72]);
                for (ky = [58.0, 78.0, 103.0])
                    offset(r = r_k, $fn = 16) offset(r = -r_k, $fn = 16)
                        translate([-4.58, ky - 0.62])
                            square([0.55, 1.24]);
                for (kx = is_left ? [-13.5, -20.0] : [-14.5, -28.0, -42.5])
                    offset(r = r_k, $fn = 16) offset(r = -r_k, $fn = 16)
                        translate([kx - 0.62, 110.42])
                            square([1.24, 0.55]);
            }
        }
    }
}

// Optional Multimaterial (MMU/AMS/toolchanger) OR Standalone Slip-In 95A TPU USB-C Sealing Gasket Collar!
// Printed 100% flat & support-free on z = 0 (0.80 mm axial thickness = 4x 0.20 mm layers; 0.80 mm radial wall!).
//   - Inner sealing bore: 8.54 x 2.80 mm (r = 0.80 mm) -> 0.20 mm uniform radial contact onto real STEP 8.94 x 3.20 (r = 1.00) metal barrel,
//     staying >= +0.10 mm clear of the 8.34 x 2.56 (r = 0.70) plug mouth (ZERO plug insertion obstruction!).
//   - Stepped/chamfered outer profile (10.78 x 4.40 r=1.60 rear +/-X captive flange -> 45-deg step -> 10.14 x 4.40 r=1.60 front nose)
//     keeps z_world = 1.550..5.950 mm (+0.200 mm clear below z=6.15 perimeter TPU gasket & 0.600 mm = 3-layer PETG cover roof over USB-C recess!).
//   - World seated transform: translate([USBC_X, USBC_GASK_Y0, USBC_ZC]) rotate([-90, 0, 0]) tpu_usb_gasket();
module tpu_usb_gasket() {
    w_in = USBC_W - 2 * USBC_GASK_INT;           // 8.54 mm
    h_in = USBC_H - 2 * USBC_GASK_INT;           // 2.80 mm
    r_in = USBC_R - USBC_GASK_INT;               // 0.80 mm
    w0   = w_in + 2 * USBC_GASK_WALL0;           // 10.14 mm (0.80 mm radial wall!)
    h0   = h_in + 2 * USBC_GASK_WALL0;           // 4.40 mm (z_world = 1.550..5.950 mm!)
    r0   = r_in + USBC_GASK_WALL0;               // 1.60 mm
    w1   = w_in + 2 * USBC_GASK_WALL1_X;         // 10.78 mm (+0.12 mm/side captive +/-X retention lock over w0_rec=10.54!)
    h1   = h0;                                   // 4.40 mm (z_world_max = 5.950 mm -> +0.200 mm clear below z=6.15 perimeter gasket!)
    r1   = r0;                                   // 1.60 mm (monotonically >= 0.80 mm radial wall everywhere!)
    t_ax = USBC_GASK_Y1 - USBC_GASK_Y0;          // 0.80 mm axial thickness
    color([0.10, 0.72, 0.78])
    difference() {
        union() {
            // Rear captive retention shoulder (z_stl = 0.00..0.33 -> y_world = 111.83..112.16)
            linear_extrude(height = 0.33)
                stadium_2d(w1, h1, r1);
            // 45-deg self-supporting taper from rear shoulder to front sealing nose (z_stl = 0.33..0.47 -> y_world = 112.16..112.30)
            hull() {
                translate([0, 0, 0.32]) linear_extrude(height = 0.02) stadium_2d(w1, h1, r1);
                translate([0, 0, 0.46]) linear_extrude(height = 0.02) stadium_2d(w0, h0, r0);
            }
            // Front sealing nose (z_stl = 0.47..0.80 -> y_world = 112.30..112.63, flush 0.02 mm behind USB-C lip!)
            translate([0, 0, 0.46])
                linear_extrude(height = t_ax - 0.46)
                    stadium_2d(w0, h0, r0);
        }
        // Continuous 360-deg stadium sealing bore (0.20 mm radial lip contact onto 8.94x3.20 r=1.00 USB-C stainless shell!)
        translate([0, 0, -0.10])
            linear_extrude(height = t_ax + 0.20)
                stadium_2d(w_in, h_in, r_in);
    }
}

module tpu_port_plug() {
    // Single-piece printable 95A TPU wet-travel rear port plug sealing BOTH tightened SW_PWR1 (-41.8) & stadium USB-C (-31.3)!
    // Compact 26.0 mm span stays 100% west of E73 ceramic RF antenna (x = [-21.3..-8.3])!
    // 100% compatible WITH or WITHOUT optional fold60_tpu_usb_gasket.stl installed (y_world >= 112.68 > 112.63 gasket front face)!
    // Printed flat support-free on pz = 0.
    // Seated transform onto Left rear face (y = HALF_D = 113.0): translate([0, HALF_D + 1.0, 1.2]) rotate([90, 0, 0])
    //   maps local (px, py, pz) -> world (px, 114.0 - pz, 1.2 + py):
    color([0.10, 0.65, 0.72])
    difference() {
        union() {
            // 1. Compact 1.0 mm exterior rear strap/flange (px = [-47.2 .. -24.0], z_world = 1.3 .. 6.1)
            translate([-47.2, 0.1, 0.0])
                rbox(23.2, 4.8, 1.0, r = 0.8);
            // Small outer pull tab on right edge (stops @ -21.4, still clear of E73 antenna!)
            translate([-24.4, 1.1, 0.0])
                rbox(3.0, 2.8, 1.0, r = 0.6);
            // 2a. Rounded stadium outer plug-boot collar seal @ x=-31.3, z_world=3.75 (py=2.55)
            // Fits 13.00 mm outer boot pocket with +0.12 mm/side TPU retention interference (13.24 mm wide)!
            // Stops @ y_world = 112.68 (pz = 1.32) -> +0.03 mm clear of USB-C mouth (112.65) & +0.05 mm clear of TPU USB-C gasket (112.63)!
            translate([USBC_X, USBC_ZC - 1.2, 0.80])
                linear_extrude(height = 0.52)
                    stadium_2d(USBC_BOOT_W + 0.24, 4.60, 2.00);
            // 2b. Standard hollow/slotted USB-C stadium dust plug tongue (8.10 x 2.30 mm w/ r=0.65 rounded corners centered @ x=-31.3, z_world=3.75 -> py=2.55)
            // Matches real STEP inner cavity (8.34 x 2.56, r=0.70, z=2.47..5.03) with +0.12 mm radial clearance!
            translate([USBC_X, USBC_ZC - 1.2, 0.80])
                linear_extrude(height = 3.55)
                    stadium_2d(8.10, 2.30, 0.65);
            // 3. SW_PWR1 pill-shaped protective cup boss @ x=-41.8, z_world=2.94 (py=1.74, z_world=[1.52..4.36])
            // 5.20 x 2.84 mm (r=0.90) -> +0.10 mm/side controlled retention interference into left_shell's 5.00 x 2.80 mm pill slot
            // while clearing left_cover's z=4.42 pill roof by +0.06 mm!
            // Stops @ y_world = 112.25 (pz = 1.75) -> +0.15 mm strictly clear of Left PCB FR-4 (y<=112.10) & +0.65 mm clear of MSK12C02 body!
            // Cup walls: bottom = 0.68 mm, top = 0.74 mm, sides = 0.85 mm, rear strap = 0.82 mm (all >= 0.60 mm reliable TPU print!)
            translate([PWR_SW_X, 2.94 - 1.2, 0.80])
                linear_extrude(height = 0.95)
                    stadium_2d(PWR_SLOT_W + 0.20, 2.84, PWR_SLOT_R);
        }
        // Cut internal 6.80 x 1.10 mm paddle slot inside USB-C dust plug tongue (clears 6.69 x 0.70 mm real STEP center tongue!)
        translate([USBC_X - 3.40, (USBC_ZC - 1.2) - 0.55, 1.10])
            rbox(6.80, 1.10, 3.50, r = 0.30);
        // Cut internal 3.50 x 1.42 mm protective pill cavity inside SW_PWR1 cup (x=[-43.55..-40.05], z=[2.20..3.62], pz=[0.82..2.00])
        // Clears BOTH real MSK12C02 STEP mesh (y<=113.05) AND full z=[2.25..3.50] low switch travel sweep (0.000 mm^3 overlap!) w/ 0.68 mm bottom & 0.82 mm solid rear strap!
        translate([PWR_SW_X, 2.91 - 1.2, 0.82])
            linear_extrude(height = 1.18)
                stadium_2d(3.50, 1.42, 0.35);
    }
}

// Helper: 2D active front groove plan mask across ALL FIVE thumb keys (t0..t4, ~92 mm continuous locking bead!)
module front_groove_active_plan_2d_left(trim_end = 0.0) {
    front_groove_span_2d_left(trim_end = trim_end + 0.65, depth = 14.0);
}

// Single pre-grooved key bellows tile (cached once by CGAL and instanced 31x with zero 3D cross-booleans!):
// Includes central 0.16 mm pad + underside plunger boss + 2 concentric zero-bridge 45-deg circular V-bellows rings.
// Local installed Z: z_local = TPU_DOME_H (1.61) is bed-flat z_world = 6.86; z_local = 1.11 is trough/plunger z_world = 6.36.
module tpu_key_bellows_cell() {
    z_top  = TPU_DOME_H;                       // 1.61 mm (z_world = 6.86, bed-flat when inverted)
    z_ceil = TPU_CEIL_Z - TPU_BASE_Z;          // 1.11 mm (z_world = 6.36, +0.210 mm over cap)
    z_roof_in = z_top - TPU_ROOF_T;            // 1.45 mm (z_world = 6.70)
    z_apx  = z_top - TPU_BELLOWS_H;            // 1.27 mm (z_world = 6.52, crisp 45-deg V-apex)
    h_tot  = z_top - z_ceil;                   // 0.50 mm
    r_outer = TPU_BELLOWS_PAD_R + TPU_BELLOWS_WAVES * TPU_BELLOWS_PITCH; // 6.43 mm
    // Single clean revolve of exact 2D cross-section (100% 2-manifold, zero boolean overhead!)
    // Outer (top/bed-facing) profile runs from r=0..r_outer+0.08 with 2 crisp 45-deg V-grooves;
    // Inner (bottom/cap-facing) profile runs back from r_outer+0.08..0 with 2 matching 45-deg troughs + central plunger boss!
    r0 = TPU_BELLOWS_PAD_R;
    p  = TPU_BELLOWS_PITCH;
    wxy = TPU_BELLOWS_WALL_XY;
    h  = TPU_BELLOWS_H;
    // Build exact closed 2D RZ polygon for rotate_extrude (zero overlaps, zero self-intersections, 0 OrcaSlicer --strict warnings!)
    // Wave 0: [r0, r0+p], Wave 1: [r0+p, r0+2p]; sharp 45-deg V-groove apex (r0_a, r1_a) with self-supporting cap-side mound!
    r0_in_b  = r0 + wxy;
    r0_out_b = r0 + p - wxy;
    r0_a     = 0.5 * (r0_in_b + r0_out_b);
    r1 = r0 + p;
    r1_in_b  = r1 + wxy;
    r1_out_b = r1 + p - wxy;
    r1_a     = 0.5 * (r1_in_b + r1_out_b);

    rotate_extrude($fn = 32)
        polygon([
            // Bed-flat top profile (r = 0 -> r_outer + 0.08, dipping into 2 crisp exact 45-deg V-grooves!)
            [0,                  z_top],
            [r0_in_b,            z_top],
            [r0_a,               z_apx],
            [r0_out_b,           z_top],
            [r1_in_b,            z_top],
            [r1_a,               z_apx],
            [r1_out_b,           z_top],
            [r_outer + 0.08,     z_top],
            // Cap-facing underside profile (r = r_outer + 0.08 -> 0, with 2 matching mounds + central plunger boss!)
            [r_outer + 0.08,     z_roof_in],
            [r_outer,            z_roof_in],
            [r1_a + wxy / 2.0,   z_ceil],
            [r1_a - wxy / 2.0,   z_ceil],
            [r1,                 z_roof_in],
            [r0_a + wxy / 2.0,   z_ceil],
            [r0_a - wxy / 2.0,   z_ceil],
            [r0,                 z_roof_in],
            [TPU_PLUNGER_R_TOP,  z_roof_in],
            [TPU_PLUNGER_R_BOT,  z_ceil],
            [0,                  z_ceil]
        ]);
}

module tpu_keycover_left() {
    // Print inverted at 0.08 mm Extra Fine LH (Arachne, 0 supports), with the 0.16 mm crests dead-flat on the bed.
    // All 31 keys per half (62 total) feature FEA-verified zero-bridge 2-wave 45-deg circular bellows + central
    // underside plunger boss + continuous perimeter edge-relief wave, slashing 95A TPU typing mush 9-13x while
    // keeping a 100% unbroken spill-proof sheet (z_world = 6.36..6.86 mm -> >=0.21 mm cap & >=0.28 mm folded clearance!).
    // All clamping skirts & front retention apron use 0.12 mm monotonic <=43.5-deg Z-steps for 0 OrcaSlicer --strict warnings!
    z0_w = TPU_BASE_Z; // 5.25 mm
    z_top = TPU_DOME_H; // 1.61 mm (z_world = 6.86 mm)
    z_ceil = TPU_CEIL_Z - z0_w; // 1.11 mm (z_world = 6.36 mm)
    t_sk = 0.64; // Nominal skirt wall at main Z planes.
    step_z = 0.12; // <=0.11 mm lateral step (<27% of 0.42 mm nozzle width -> 0 floating regions at 0.08 mm LH!)
    step_b = 0.08; // Exact 0.08 mm Z-steps on the shallow 0.50 mm perimeter edge-relief wave
    layer_overlap = 0.015;
    cut_below = 0.017;
    cut_above = 0.023;
    h_tot = z_top - z_ceil; // 0.50 mm
    w_perim_tot = TPU_PERIM_WAVE_W + TPU_BELLOWS_WALL_XY; // 1.06 mm inward from inner perimeter wall (-0.45..-1.51 mm)
    r_cell_hole = TPU_BELLOWS_PAD_R + TPU_BELLOWS_WAVES * TPU_BELLOWS_PITCH; // 6.43 mm

    color([0.16, 0.72, 0.78, 0.72])
    union() {
        // 0. 31 pre-grooved 2-wave 45-deg circular bellows + plunger boss tiles (0 boolean overhead, instant CGAL reuse!)
        at_keys_left()
            tpu_key_bellows_cell();

        // 1a + 1d - A1. Continuous 0.16 mm bed-flat web around the 31 circular bellows tiles + 45-deg perimeter edge-relief wave
        difference() {
            union() {
                // 1a. Continuous 0.16 mm bed-flat web around the 31 circular bellows tiles (z_world = 6.70..6.86 mm)
                translate([0, 0, z_top - TPU_ROOF_T])
                    linear_extrude(height = TPU_ROOF_T)
                        difference() {
                            tpu_keycover_top_2d_left(0.0);
                            at_keys_left()
                                circle(r = r_cell_hole, $fn = 32);
                        }

                // 1b. Uniform 0.45 mm outer keywell perimeter wall (z_world = 5.25..6.86 mm -> z_local = 0.00..1.61 mm)
                linear_extrude(height = z_top)
                    difference() {
                        tpu_keycover_top_2d_left(0.0);
                        tpu_keycover_top_2d_left(-TPU_DOME_WALL);
                    }

                // 1d. Continuous 45-deg Perimeter Edge-Relief Wave mound hugging inside the Alpha & Thumb perimeter walls
                //     (offset -0.45..-1.51 mm, z_world = 6.36..6.86 mm; full h_tot depth -> exact 0.160 mm trough roof everywhere!)
                for (k = [0 : 6]) {
                    d_lo = k * step_b;
                    d_hi = min(h_tot, (k + 1) * step_b);
                    if (d_hi > d_lo + 1e-4) {
                        off_out = -TPU_DOME_WALL + 0.04;
                        off_in  = -(TPU_DOME_WALL + w_perim_tot) + d_lo;
                        if (off_out > off_in + 0.05) {
                            z_hi_m = (k == 0) ? z_top : (z_top - d_lo + layer_overlap);
                            z_lo_m = z_top - d_hi;
                            translate([0, 0, z_lo_m])
                                linear_extrude(height = z_hi_m - z_lo_m)
                                    difference() {
                                        tpu_keycover_top_2d_left(off_out);
                                        tpu_keycover_top_2d_left(off_in);
                                    }
                        }
                    }
                }
            }
            // A1. Continuous 45-deg Perimeter Edge-Relief bed-side V-groove inside the 0.45 mm outer wall (offset -0.45..-1.13 mm)
            //     Non-commensurate 0.043 mm Z-steps avoid coplanar faces with 1d's 0.08 mm steps (0 degenerates) & taper to crisp V-apex!
            for (k = [0 : 8]) {
                d_lo = k * 0.043;
                d_hi = min(TPU_BELLOWS_H, (k + 1) * 0.043);
                if (d_hi > d_lo + 1e-4) {
                    off_out = -TPU_DOME_WALL - d_lo;
                    off_in  = -(TPU_DOME_WALL + TPU_PERIM_WAVE_W) + d_lo;
                    if (off_out > off_in + 0.015) {
                        z_hi_c = (k == 0) ? (z_top + 0.05) : (z_top - d_lo + cut_above);
                        z_lo_c = z_top - d_hi;
                        translate([0, 0, z_lo_c])
                            linear_extrude(height = z_hi_c - z_lo_c)
                                difference() {
                                    tpu_keycover_top_2d_left(off_out);
                                    tpu_keycover_top_2d_left(off_in);
                                }
                    }
                }
            }
        }

        // 2 + 3 - B. Under-cover clamping skirt (3.5 sides) + front thumb-dip retention skirt minus unified hollow B
        //            Grouping Section 2 & 3 outer under one difference(..., B) guarantees 0 coplanar edge degenerates
        //            at the z=4.30 thumb-dip junction while keeping OpenCSG preview trees tiny (0 warnings)!
        difference() {
            union() {
                // 2. Monotonic 34.2-deg (0.68x) under-cover clamping skirt (3.5 sides, z_world = 4.30..5.70 mm)
                difference() {
                    intersection() {
                        union() {
                            for (i = [0 : 11]) {
                                zw = TPU_SKIRT_Z_TOP - i * step_z;
                                zw_bot = max(TPU_SKIRT_Z_BOT, zw - step_z);
                                dr = min(1.05, 0.68 * (TPU_SKIRT_Z_TOP - zw_bot + 0.06));
                                z_lo = zw_bot - z0_w;
                                z_hi = zw - z0_w + layer_overlap;
                                if (zw > TPU_SKIRT_Z_BOT + 1e-4)
                                    translate([0, 0, z_lo])
                                        linear_extrude(height = z_hi - z_lo)
                                            tpu_keycover_top_2d_left(dr);
                            }
                        }
                        translate([0, 0, TPU_SKIRT_Z_BOT - z0_w - 0.05])
                            linear_extrude(height = (TPU_SKIRT_Z_TOP - TPU_SKIRT_Z_BOT) + 0.15)
                                intersection() {
                                    shell_2d_left(inset = 1.05, corner_r = 2.5);
                                    translate([-HALF_W - 2, -2]) square([HALF_W + 2 - 4.35, HALF_D + 4]);
                                }
                    }
                    translate([0, 0, TPU_SKIRT_Z_BOT - z0_w - 0.10])
                        linear_extrude(height = (TPU_SKIRT_Z_TOP - TPU_SKIRT_Z_BOT) + 0.25)
                            union() {
                                cover_2d_left(expand = -0.65);
                                thumb_dip_plan_2d_left(margin = 0.55, depth = 10.0);
                                thumb_dip_plan_2d_left(margin = -1.65, depth = 4.0);
                                for (mp = MAG_POS_L)
                                    translate([mp[0], mp[1]]) circle(r = 3.40, $fn = 36);
                            }
                }

                // 3. Hardened Option C solid captive TPU front retention bead across ALL FIVE thumb keys (t0..t4)!
                //    - Strict <= 39.35-deg max TPU overhang inverted (0.82x slope evaluated at zw -> strictly <= 40.0-deg invariant!)
                //    - Above z=5.14 (inside cover Z-span): ONE outer clipper at exp=0.888, margin=+0.35, depth=9.50 -> 0 cover overlap & 0 coplanar Z=1.71 pair!
                //    - Transition z=4.50..5.15: flares under cover corner brows from margin=+0.35 to margin=-1.35 into >= 0.78 mm neck (exp=0.89, >= 0.78 mm even at S28!)
                //    - Inside groove (z_world = 3.78..4.50): flares at <= 39.35 deg (evaluated at zw!) into 0.555 mm groove to exp=1.46 (0.520 mm positive undercut!)
                //    - Lock crest (3.15..3.78) + 38-deg inward insertion nose (2.75..3.15): >= 1.353 mm solid TPU bead core even at S28 corner!
                // 3a1. Upper flare inside cover Z-span (z_world = 5.14..6.78, constant margin=+0.35 & depth=9.50 applied ONCE outside loop!)
                intersection() {
                    union() {
                        for (i = [0 : 20]) {
                            zw = 6.78 - i * step_b;
                            zw_bot = max(5.14, zw - step_b);
                            dr = max(0.0, 0.82 * (6.78 - zw));
                            z_lo = zw_bot - z0_w;
                            z_hi = min(z_top - 0.02, zw - z0_w + layer_overlap);
                            if (zw > 5.14 + 1e-4)
                                translate([0, 0, z_lo])
                                    linear_extrude(height = z_hi - z_lo)
                                        tpu_keycover_top_2d_left(dr);
                        }
                    }
                    translate([0, 0, 5.14 - z0_w - 0.05])
                        linear_extrude(height = (6.78 - 5.14) + 0.15)
                            intersection() {
                                pcb_2d_left(expand = 0.888);
                                thumb_dip_plan_2d_left(margin = 0.35, depth = 9.50);
                            }
                }
                // 3a2. Lower neck ramp below cover bezel (z_world = 4.50..5.16, margin ramps +0.35 -> -0.11 at 35.8 deg, depth=9.50 applied ONCE outside!)
                intersection() {
                    union() {
                        for (i = [0 : 8]) {
                            zw = 5.16 - i * step_b;
                            zw_bot = max(4.50, zw - step_b);
                            dr = max(0.0, 0.82 * (6.78 - zw));
                            m_val = max(-0.65, 0.35 - 0.72 * (5.16 - zw));
                            z_lo = zw_bot - z0_w;
                            z_hi = zw - z0_w + layer_overlap;
                            if (zw > 4.50 + 1e-4)
                                translate([0, 0, z_lo])
                                    linear_extrude(height = z_hi - z_lo)
                                        intersection() {
                                            tpu_keycover_top_2d_left(dr);
                                            thumb_dip_plan_2d_left(margin = m_val, depth = 14.0);
                                        }
                        }
                    }
                    translate([0, 0, 4.50 - z0_w - 0.05])
                        linear_extrude(height = (5.16 - 4.50) + 0.15)
                            intersection() {
                                pcb_2d_left(expand = 0.890);
                                thumb_dip_plan_2d_left(margin = -1.5, depth = 9.50);
                            }
                }
                // 3b. Upper groove ramp (z_world = 3.78..4.50): flares outward at <= 39.35 deg (evaluated at zw -> 0 off-by-one step!) from exp=0.89 to exp=1.46
                intersection() {
                    union() {
                        for (i = [0 : 8]) {
                            zw = 4.50 - i * step_b;
                            zw_bot = max(3.78, zw - step_b);
                            dr = 0.82 * (6.78 - zw);
                            m_val = max(-0.65, 0.35 - 0.72 * (5.16 - zw));
                            exp_g = min(1.46, 0.89 + 0.82 * (4.50 - zw));
                            end_trim = max(0.0, 1.46 - exp_g) * 1.15;
                            z_lo = zw_bot - z0_w;
                            z_hi = zw - z0_w + layer_overlap;
                            if (zw > 3.78 + 1e-4)
                                translate([0, 0, z_lo])
                                    linear_extrude(height = z_hi - z_lo)
                                        intersection() {
                                            tpu_keycover_top_2d_left(dr);
                                            thumb_dip_plan_2d_left(margin = m_val, depth = 14.0);
                                            union() {
                                                pcb_2d_left(expand = 0.890 - 0.001 * (i % 2));
                                                intersection() {
                                                    pcb_2d_left(expand = exp_g);
                                                    front_groove_active_plan_2d_left(trim_end = end_trim);
                                                }
                                            }
                                        }
                        }
                    }
                    translate([0, 0, 3.78 - z0_w - 0.05])
                        linear_extrude(height = (4.50 - 3.78) + 0.15)
                            thumb_dip_plan_2d_left(margin = -1.5, depth = 9.50);
                }
                // 3c + 3d. Monolithic lock crest (3.15..3.78) + 38-deg inward insertion nose (2.75..3.15): single 0.888 backing wall (0 coplanar seams w/ 3b!)
                intersection() {
                    union() {
                        translate([0, 0, 2.75 - z0_w])
                            linear_extrude(height = (3.78 - 2.75) + layer_overlap)
                                pcb_2d_left(expand = 0.888);
                        translate([0, 0, 3.15 - z0_w])
                            linear_extrude(height = (3.78 - 3.15) + layer_overlap)
                                intersection() {
                                    pcb_2d_left(expand = 1.46);
                                    front_groove_active_plan_2d_left(trim_end = 0.0);
                                }
                        for (i = [0 : 4]) {
                            zw = 3.15 - i * step_b;
                            zw_bot = max(2.75, zw - step_b);
                            exp_g = max(1.14, 1.46 - 0.80 * (3.15 - zw_bot));
                            end_trim = max(0.0, 1.46 - exp_g) * 1.15;
                            z_lo = zw_bot - z0_w;
                            z_hi = zw - z0_w + layer_overlap;
                            if (zw > 2.75 + 1e-4)
                                translate([0, 0, z_lo])
                                    linear_extrude(height = z_hi - z_lo)
                                        intersection() {
                                            pcb_2d_left(expand = exp_g);
                                            front_groove_active_plan_2d_left(trim_end = end_trim);
                                        }
                        }
                    }
                    translate([0, 0, 2.75 - z0_w - 0.05])
                        linear_extrude(height = (3.78 - 2.75) + 0.15)
                            intersection() {
                                tpu_keycover_top_2d_left(0.82 * (6.78 - 3.78));
                                thumb_dip_plan_2d_left(margin = -0.65, depth = 9.50);
                            }
                }
            }
            // A. Unified full-height interior cavity for Section 2 & 3 (strictly preserves +0.215 mm clearance to ALL 31 16.25 mm caps!)
            translate([0, 0, -3.50])
                linear_extrude(height = z_top + 3.55)
                    tpu_keycover_top_2d_left(-TPU_DOME_WALL);
            // B. Monotonic 39.7-deg inner relief strictly >= 1.35 mm behind outer bead wall (keeps chunky >= 1.35 mm solid TPU bead
            //    everywhere across t0..t4 with ZERO 90-deg internal steps, ZERO floating islands, and ZERO hollow 0.64 mm ribbon!)
            //    Non-commensurate 0.083 mm Z-steps avoid coplanar Z seams with Section 3's 0.080 mm steps (0 degenerates!).
            intersection() {
                union() {
                    for (i = [0 : 24]) {
                        zw = 4.65 - i * 0.083;
                        zw_bot = max(2.65, zw - 0.083);
                        dr_in = max(0.0, 0.83 * (6.78 - zw_bot) - 1.35);
                        z_lo = zw_bot - z0_w - cut_below;
                        z_hi = zw - z0_w + cut_above;
                        if (zw > 2.65 + 1e-4 && dr_in > 0.05)
                            translate([0, 0, z_lo])
                                linear_extrude(height = z_hi - z_lo)
                                    tpu_keycover_top_2d_left(dr_in);
                    }
                }
                translate([0, 0, 2.55 - z0_w])
                    linear_extrude(height = 2.20)
                        pcb_2d_left(expand = 0.02);
                translate([0, 0, 2.55 - z0_w])
                    linear_extrude(height = 2.20)
                        thumb_dip_plan_2d_left(margin = 0.40, depth = 16.0);
            }
        }

        // 2b. Monolithic Alpha-Thumb Divider Arch (z_world = 3.02..4.38 -> z_local = -2.23..-0.87 mm)
        //     Strictly clipped to x in [-50.50..-47.20], tapering outer Y from [22.20..25.10] -> [22.90..24.40] (1.50 mm slim arch)
        //     as inner walls converge at 38.0 deg -> 100% perimeter fusion across 4-5 layers with 0.00 mm bridge in Orca & PrusaSlicer!
        for (i = [0 : 17]) {
            zw = 4.38 - i * step_b;
            zw_bot = max(3.02, zw - step_b);
            dz_b = 4.38 - zw_bot;
            dr = 0.94 + 0.78 * dz_b;
            y_in = min(0.70, 0.72 * dz_b);
            z_lo = zw_bot - z0_w;
            z_hi = zw - z0_w + layer_overlap;
            if (zw > 3.02 + 1e-4)
                translate([0, 0, z_lo])
                    linear_extrude(height = z_hi - z_lo)
                        difference() {
                            intersection() {
                                tpu_keycover_top_2d_left(dr);
                                translate([-50.50, 22.20 + y_in]) square([3.30, 2.90 - 2 * y_in]);
                                pcb_2d_left(expand = 0.0);
                            }
                            tpu_keycover_top_2d_left(-TPU_DOME_WALL);
                            cover_2d_left(expand = -0.65);
                            thumb_dip_plan_2d_left(margin = 0.55, depth = 10.0);
                            for (mp = MAG_POS_L)
                                translate([mp[0], mp[1]]) circle(r = 3.40, $fn = 36);
                        }
        }
    }
}

// ============================================================================
// Visualization Helpers: Split Hinge Pins & True Kinematic 30 mm High-Flex FFC
// ============================================================================
module hinge_pin_rods() {
    // Standard Ø1.75 mm 3D-printer filament hinge pins (PETG/Nylon/PLA; cut ~36.5 / ~51 mm & heat-mushroom tips flush in Ø2.56x1.0 conical countersinks!)
    color([0.427, 0.157, 0.851]) {
        // Lower Ø1.75 x 35.2 mm filament pin (y = 5.0..40.2; seats against 0.80 mm blind FFC stop, 1.0 mm outer flare @ y=4.0..5.0!)
        translate([0, 40.2, SLAB_H])
        rotate([90, 0, 0])
            cylinder(d = PIN_D, h = 35.2);
        // Upper Ø1.75 x 49.5 mm filament pin (y = 57.8..107.3; seats against 0.80 mm blind FFC stop, 1.0 mm outer flare @ y=107.3..108.5!)
        // Pin-free center FFC gap: y = 40.2..57.8 mm (17.6 mm completely clear, blocked by 0.80 mm blind stops!)
        translate([0, 107.3, SLAB_H])
        rotate([90, 0, 0])
            cylinder(d = PIN_D, h = 49.5);
    }
}

// Helper: sweep a 0.30 mm thick x 7.5 mm wide (14-pin 0.5 mm) ribbon along 2D (x, z) polyline pts
module ffc_sweep_2d(pts, thick = 0.30) {
    translate([0, FFC_Y + 3.75, 0])
    rotate([90, 0, 0])
    linear_extrude(height = 7.5)
        for (i = [0 : len(pts) - 2])
            hull() {
                translate(pts[i])     circle(r = thick / 2.0, $fn = 12);
                translate(pts[i + 1]) circle(r = thick / 2.0, $fn = 12);
            }
}

// True Open-State 30.0 mm Type-A FFC Path (6.0 mm blue rigid stiffeners, 18.0 mm flexible span):
//   J_FFC_L1/R1 @ (+/-11.80, 45.0) -> closed mouths at x_m = +/-8.975 mm, nominal z0 = 2.95 mm, d_ins = 4.05 mm.
//   Rigid 6.0 mm stiffeners protrude 1.95 mm from each mouth to x_t = +/-7.025 mm.
//   Exact 18.000 mm AGM clamped-clamped 0-deg Euler-elastica arch peaking at z_ctr = 7.936 mm (z_top = 8.086 mm, R_min = 2.93 mm)
//   completely unobstructed between the flanking supported hinge knuckles (0.000 mm^3 collision on tested 0 & 180 deg endpoint cable meshes!).
module ffc_ribbon_open() {
    x_m = FFC_X_C - 2.825; // 8.975 mm
    p_s = 6.0 - 4.05;      // 1.95 mm protruding stiffener per end
    x_t = x_m - p_s;       // 7.025 mm
    z0  = 2.95;            // Nominal FFC centerline in AFC07 3D slot (0.50..1.55 mm above PCB z=2.10)

    // Rigid 6.0 mm blue PET stiffener segments protruding from closed ZIF mouths
    color([0.16, 0.45, 0.82]) {
        ffc_sweep_2d([ [-x_m, z0], [-x_t, z0] ], thick = 0.30);
        ffc_sweep_2d([ [ x_t, z0], [ x_m, z0] ], thick = 0.30);
    }

    // Exact 49-point AGM clamped-clamped 0-deg Euler-elastica centerline (arc length = 18.000 mm, z_ctr = 7.936 mm, z_top = 8.086 mm)
    pts = [
        [ -7.025,  2.950], [ -6.651,  2.974], [ -6.283,  3.045], [ -5.927,  3.161], [ -5.586,  3.317], [ -5.265,  3.510],
        [ -4.964,  3.734], [ -4.684,  3.983], [ -4.423,  4.253], [ -4.179,  4.538], [ -3.949,  4.834], [ -3.729,  5.137],
        [ -3.512,  5.443], [ -3.296,  5.750], [ -3.076,  6.053], [ -2.846,  6.349], [ -2.602,  6.634], [ -2.341,  6.903],
        [ -2.061,  7.153], [ -1.760,  7.376], [ -1.439,  7.569], [ -1.098,  7.726], [ -0.742,  7.841], [ -0.374,  7.912],
        [  0.000,  7.936], [  0.374,  7.912], [  0.742,  7.841], [  1.098,  7.726], [  1.439,  7.569], [  1.760,  7.376],
        [  2.061,  7.153], [  2.341,  6.903], [  2.602,  6.634], [  2.846,  6.349], [  3.076,  6.053], [  3.296,  5.750],
        [  3.512,  5.443], [  3.729,  5.137], [  3.949,  4.834], [  4.179,  4.538], [  4.423,  4.253], [  4.684,  3.983],
        [  4.964,  3.734], [  5.265,  3.510], [  5.586,  3.317], [  5.927,  3.161], [  6.283,  3.045], [  6.651,  2.974],
        [  7.025,  2.950]
    ];

    color([0.92, 0.62, 0.18])
        ffc_sweep_2d(pts, thick = 0.28);
}

// True Folded-State 180-deg 30.0 mm Type-A FFC Path (ZERO pin collision; recessed ~1.35 mm at 6.0 mm stiffeners / >= 1.33 mm across +/-0.5 mm stiffeners inside KNUCKLE_R=2.20!):
//   Blue rigid 6.0 mm stiffeners protrude 1.95 mm from (-8.975, 2.95) & (-8.975, 11.05) to x_t = -7.025 mm.
//   Flexible 18.00 mm span: visual semicircle R = 4.05 mm centered at (-4.387, 7.00); exact minimum-energy clamped hairpin elastica
//   reaches x_outer = +0.02 mm nominal and +0.845 mm (t=0.28) / +0.855 mm (t=0.30) at 31.0 mm shallow (R_min = 3.26 mm, ~1.05 mm recess; >= 1.03 mm across +/-0.5 mm stiffeners, >= 1.00 mm enforced!).
module ffc_ribbon_folded() {
    x_m = -(FFC_X_C - 2.825); // -8.975 mm
    p_s = 6.0 - 4.05;         // 1.95 mm protruding stiffener per end
    x_t = x_m + p_s;          // -7.025 mm
    z0  = 2.95;
    z1  = 2 * SLAB_H - z0;    // 11.05 mm
    R   = SLAB_H - z0;        // 4.05 mm
    s   = (18.0 - 3.14159265 * R) / 2.0; // 2.6383 mm
    xc  = x_t + s;            // -4.3867 mm -> visual semicircle apex -0.3367 mm (31.0 mm elastica outer <= +0.855 mm inside KNUCKLE_R=2.20!)
    n   = 28;

    // Rigid 6.0 mm blue PET stiffeners protruding from both folded ZIF mouths
    color([0.16, 0.45, 0.82]) {
        ffc_sweep_2d([ [x_m, z0], [x_t, z0] ], thick = 0.30);
        ffc_sweep_2d([ [x_m, z1], [x_t, z1] ], thick = 0.30);
    }

    pts = concat(
        [ [x_t, z0] ],
        [ for (i = [0 : n]) [xc + R * cos(-90 + 180 * i / n), SLAB_H + R * sin(-90 + 180 * i / n)] ],
        [ [x_t, z1] ]
    );

    color([0.92, 0.62, 0.18])
        ffc_sweep_2d(pts, thick = 0.28);
}

module bk06_reference_outline() {
    color([0.88, 0.18, 0.18, 0.60])
    translate([-158.0, 3.5, -0.4])
    difference() {
        rbox(158.0, 102.0, 0.6, r = 6.0);
        translate([1.4, 1.4, -0.2])
            rbox(155.2, 99.2, 1.0, r = 5.0);
    }
}

// ============================================================================
// Render & STL Export Modes
// ============================================================================
if (MODE == "deployed") {
    color([0.92, 0.94, 0.96, 0.7])
        translate([-195, -35, -1.3])
            cube([390, 185, 1.0]);
    left_shell(show_internals = true);
    right_shell(show_internals = true);
    translate([0, 0, SLAB_H - COVER_T]) left_elec_cover();
    translate([0, 0, SLAB_H - COVER_T]) right_elec_cover();
    aux_buttons_assembled();
    hinge_pin_rods();
    ffc_ribbon_open();

} else if (MODE == "underside") {
    translate([0, 0, SLAB_H])
    rotate([0, 180, 0]) {
        left_shell(show_internals = true);
        right_shell(show_internals = true);
        hinge_pin_rods();
        ffc_ribbon_open();
    }

} else if (MODE == "folded") {
    left_shell(show_internals = true);
    translate([0, 0, SLAB_H - COVER_T]) left_elec_cover();
    hinge_pin_rods();
    ffc_ribbon_folded();

    // Right half rotated 180 deg around hinge axis (x = 0, z = SLAB_H): 100% 1:1 superposition!
    translate([0, 0, SLAB_H])
    rotate([0, -180, 0])
    translate([0, 0, -SLAB_H]) {
        right_shell(show_internals = true);
        translate([0, 0, SLAB_H - COVER_T]) right_elec_cover();
        aux_buttons_assembled();
    }

    bk06_reference_outline();

} else if (MODE == "exploded") {
    translate([-10, 0, 0]) {
        left_shell(show_internals = true);
        translate([0, 0, SLAB_H + 18]) left_elec_cover();
    }
    translate([10, 0, 0]) {
        right_shell(show_internals = true);
        translate([0, 0, 10]) aux_buttons_assembled();
        translate([0, 0, SLAB_H + 18]) right_elec_cover();
    }
    translate([0, 0, 14.0]) hinge_pin_rods();
    translate([0, 0, 8.0]) ffc_ribbon_open();

} else if (MODE == "hinge_section") {
    // Side-by-side XZ cross-sections facing straight toward -Y camera!
    // LEFT (-X): Folded 180-deg slice at y = 45.0 mm (pin-free!) showing hooded J_FFC covers & 30 mm FFC recessed inside flanking KNUCKLE_R=2.20 knuckles!
    translate([-26, 0, 0])
    intersection() {
        union() {
            left_shell(show_internals = true);
            translate([0, 0, SLAB_H - COVER_T]) left_elec_cover();
            hinge_pin_rods();
            ffc_ribbon_folded();
            translate([0, 0, SLAB_H])
            rotate([0, -180, 0])
            translate([0, 0, -SLAB_H]) {
                right_shell(show_internals = true);
                translate([0, 0, SLAB_H - COVER_T]) right_elec_cover();
            }
        }
        translate([-22, FFC_Y, -2])
            cube([26, 14.0, 20]);
    }

    // CENTER: Open 0-deg slice at y = 45.0 mm showing hooded J_FFC covers & exact 18.000 mm AGM Euler-elastica arch (z_ctr=7.94, z_top=8.09 mm)!
    translate([8, 0, 0])
    intersection() {
        union() {
            left_shell(show_internals = true);
            right_shell(show_internals = true);
            translate([0, 0, SLAB_H - COVER_T]) left_elec_cover();
            translate([0, 0, SLAB_H - COVER_T]) right_elec_cover();
            ffc_ribbon_open();
            hinge_pin_rods();
        }
        translate([-18, FFC_Y, -2])
            cube([36, 14.0, 14]);
    }

    // RIGHT (+X): Open 0-deg slice at y = 69.0 mm showing solid spine, L-covers & Ø1.75 filament knuckle!
    translate([42, -(69.0 - FFC_Y), 0])
    intersection() {
        union() {
            left_shell(show_internals = true);
            right_shell(show_internals = true);
            translate([0, 0, SLAB_H - COVER_T]) left_elec_cover();
            translate([0, 0, SLAB_H - COVER_T]) right_elec_cover();
            hinge_pin_rods();
        }
        translate([-12, 69.0, -2])
            cube([24, 14.0, 16]);
    }

} else if (MODE == "stl_left") {
    left_shell(show_internals = false);

} else if (MODE == "stl_right") {
    right_shell(show_internals = false);

} else if (MODE == "stl_left_cover" || MODE == "stl_cover") {
    // Flipped 180 deg so smooth planar outer face (z_world = 6.75 mm) sits dead-flat on print bed -> 100% support-free!
    translate([0, 0, COVER_BODY_T])
    rotate([0, 180, 0])
        left_elec_cover();

} else if (MODE == "stl_right_cover") {
    // Flipped 180 deg so smooth planar outer face (z_world = 6.75 mm) sits dead-flat on print bed -> Hall boss, spill-dam skirt,
    // 45-deg TPU clamping wedge, 9x snap tabs, PIP guide collars & 45-deg dovetails print UP 100% support-free!
    translate([0, 0, COVER_BODY_T])
    rotate([0, 180, 0])
        right_elec_cover();

} else if (MODE == "stl_aux_buttons") {
    // All 4 self-centering hollow "hat" SW_AUX1..4 caps laid flat top-face-down on z = 0 (100% support-free!)
    aux_buttons_print_plate();

} else if (MODE == "stl_tpu_aux_seal") {
    // Co-printed 95A TPU convoluted 45-deg V-pleat splash-resistant bellows + 45-deg internal dovetails + solid >=2-perimeter plunger nubs
    // Aligned 1:1 in print-bed coords with stls/fold60_right_cover.stl (z_stl = 0.85..2.89 mm, 0.000000 mm^3 overlap, 0 overhangs!)
    translate([0, 0, COVER_BODY_T])
    rotate([0, 180, 0])
        tpu_aux_seal();

} else if (MODE == "stl_tpu_gasket_left") {
    // Printed 100% flat on z = 0 (0.40 mm tall, ZERO overhang!)
    tpu_gasket_left(is_left = true);

} else if (MODE == "stl_tpu_gasket_right") {
    mirror([1, 0, 0])
        tpu_gasket_left(is_left = false);

} else if (MODE == "stl_tpu_port_plug") {
    tpu_port_plug();

} else if (MODE == "stl_tpu_usb_gasket") {
    // Printed 100% flat & support-free on z = 0 (0.80 mm axial thickness, 0.80..0.90 mm radial wall, 45-deg stepped shoulder!)
    tpu_usb_gasket();

} else if (MODE == "stl_tpu_keycover_left") {
    // Inverted so 0.16 mm bed-flat bellows crests print dead-flat on build plate (0.08 mm Extra Fine LH, Arachne) -> 45-deg bellows, under-cover skirt & front retention skirt print UP support-free!
    translate([0, 0, TPU_DOME_H])
    rotate([0, 180, 0])
        tpu_keycover_left();

} else if (MODE == "stl_tpu_keycover_right") {
    translate([0, 0, TPU_DOME_H])
    rotate([0, 180, 0])
    mirror([1, 0, 0])
        tpu_keycover_left();

} else if (MODE == "usbc_closeup") {
    // Zoomed rear-port inspection view: Left shell + realistic STEP-matched USB-C + MSK12C02 + Left wrap-around cover (+ optional slip-in TPU USB-C gasket!)
    left_shell(show_internals = true);
    translate([0, 0, SLAB_H - COVER_T]) left_elec_cover();
    if (SHOW_USB_GASKET) {
        translate([USBC_X, USBC_GASK_Y0, USBC_ZC])
        rotate([-90, 0, 0])
            tpu_usb_gasket();
    }

} else if (MODE == "usbc_closeup_exploded") {
    // Zoomed exploded view showing 50/50 split stepped/chamfered recess between Left shell & Left wrap-around cover + slip-in TPU USB-C sealing collar!
    left_shell(show_internals = true);
    translate([0, 0, SLAB_H - COVER_T + 5.5]) left_elec_cover();
    translate([USBC_X, USBC_GASK_Y0 + 3.2, USBC_ZC])
    rotate([-90, 0, 0])
        tpu_usb_gasket();

} else if (MODE == "waterproofing_kit") {
    // Exploded view of the keycovers, gaskets, buttons and rear port plug.
    left_shell(show_internals = true);
    translate([0, 0, 5.25 + 8.0]) tpu_keycover_left();
    translate([0, 0, SLAB_H - COVER_T + 17.0]) left_elec_cover();
    translate([0, 0, 6.15 + 24.0]) tpu_gasket_left(is_left = true);
    translate([USBC_X, USBC_GASK_Y0 + 4.5, USBC_ZC]) rotate([-90, 0, 0]) tpu_usb_gasket();
    translate([0, HALF_D + 11.5, 1.2]) rotate([90, 0, 0]) tpu_port_plug();
    right_shell(show_internals = true);
    translate([0, 0, 5.25 + 8.0]) mirror([1, 0, 0]) tpu_keycover_left();
    translate([0, 0, SLAB_H - COVER_T + 17.0]) right_elec_cover();
    translate([0, 0, 17.0]) aux_buttons_assembled();
    translate([0, 0, 6.15 + 24.0]) mirror([1, 0, 0]) tpu_gasket_left(is_left = false);
    hinge_pin_rods();
    ffc_ribbon_open();
}
