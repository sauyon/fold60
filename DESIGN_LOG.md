# fold60 design log

Decisions that shape the current design, oldest first. Dates are when they reached `main` (UTC); references are commits or PRs. Superseded and removed decisions are dropped unless the reason is worth keeping.

## Layout and ergonomics

- **2026-12-15** (`16bc692`): Calibrate reach on an iPad tester and a 1:1 paper print before committing to the layout.
- **2026-12-15** (`06e8d3b`): 31 Kailh PG1316S keys per half, mirrored: 4 × 6 staggered rows plus five lower and two upper thumbs, 17 mm pitch, 13° splay.
- **2026-12-15** (`1966b0d`): Default keymap is Hands Down Neu with Arensito symbols.
- **2026-12-15** (`8302d07`): Four AUX buttons on the right half.
- **2026-12-15** (`73d6775`): Left-hand-only combos for bootloader and Studio unlock, so recovery never needs the right half.
- **2026-12-20** (Option B spacing): Shift the 4×6 alpha cluster by `-2.5 mm X, +4.0 mm Y` relative to the fixed thumb cluster (expanding each half from `148.0 × 109.0` to `150.5 × 113.0 mm`, unfolded `301.0 × 113.0 × 7.0 mm`, folded `150.5 × 113.0 × 14.0 mm`, with rear electronics bay, ports, and upper hinge shifted `+4.0 mm Y`), opening a `3.12 mm` solid PETG wrap-around top-cover divider bar separating the alpha and thumb wells while keeping internal cluster pitches/splay unchanged and mirrored 1:1.

## Electronics

- **2026-12-15** (`06e8d3b`): One E73 (nRF52840) on the left; the right half connects over an FFC through the hinge. One USB-C port, one battery, one firmware image.
- **2026-12-15** (`06e8d3b`): USB-C with MCP73831 charging and a P-channel power path for a single cell.
- **2026-12-15** (`8302d07`): Low standby drain: XC6206 LDO, switched battery divider, push-pull Hall sensor for fold detection.
- **2026-12-15** (`8302d07`): 32.768 kHz crystal with 18 pF loads. Keep REG1 in LDO mode (`063350e`) until DC/DC inductors are confirmed.
- **2026-12-15** (`73d6775`): Keep TS-1187A for reset and AUX buttons; IP67 alternatives did not fit or could not be sourced.
- **2026-12-15** (`73d6775`): Add the `SB_BAT1` solder bridge so battery current can be measured in series.
- **2026-12-15** (`063350e`): SOD-523 matrix diodes sit under the switches, which sets the 7.00 mm slab height.
- **2026-12-16** (#29): Keep metal and grounded hardware away from the antenna, isolate the crystal routing, damp fused VBUS. Limit TX to 0 dBm.
- **2026-12-17** (#43): RB520S-30 matrix diodes for input-low margin; PMEG6010CEJ for USB surge current.
- **2026-12-17** (#43): The slide switch drives `Q_SW1` soft-start instead of carrying battery current. Charge at 66.7 mA (`R_PROG1` 15 kΩ).
- **2026-12-17** (#51, decided): Replace the right-half MCP23017 expander with a direct matrix over a 14-pin 0.5 mm FFC (GND on each edge). Removes the I²C link, its custom driver and the expander's input-low margin problem. Fold the USB suspend/inrush/low-VBUS fixes into the same respin.
- **2026-12-17** (#51 respin): JUSHUO AFC07-S14FCC-00 ZIFs (`C38179`, bottom contact, 2.0 mm tall) with the mouth kept at ±8.975 mm. The FFC shares the 7 columns and adds 5 right rows (one 10×7 matrix) instead of sharing rows and adding 7 columns: the E73's free pads are boxed in by the SWD pads, USB pair and antenna edge, and 7 new nets would not route reliably; 5 do, and the shared columns tap the thumb-row column nets beside the left ZIF. Keep RB520S-30: the nRF52840's 0.3 × VDD input-low threshold still wants the lower forward drop, and its leakage was already cleared for 60 °C.
- **2026-12-17** (#51 respin): USB power path. `Q_INR1` soft-starts VBUS (no more than 4.8 µF is visible at the plug). U_MCU1:27 gets its own `R_VBUS1`/`C_VBM1` branch off VBUS_RAW, so a 4.40 V hub still reads 4.39 V there. `R_VBUS1` is 2.2 Ω so a 3 µH cable into the derated `C_VBM1` does not ring past 5.5 V. `D_INR1` clamps the soft-start gate on unplug. Charging still runs during USB suspend: gating PROG cleanly needs a FET that does not fit beside the charger.
- **2026-12-17** (USB suspend): `Q_CHG1` (AO3400A) sits under `R_PROG1`; P0.05 drives its gate and `R_CHGEN1` (1 MΩ) pulls it up to VCC33. Firmware turns charging off while a host that configured the board has it suspended, which keeps that case under the USB 2.0 2.5 mA limit (about 2.0 mA estimated, including BLE and HFXO). Blank, resetting or bootloader firmware, soft-off (USB detached), wall chargers and buses that never configured the board still charge, so plugging into an already-sleeping host is not covered.
- **2026-12-20** (Option B PCB respin & RF/silk polish): Respun Left, Right, and combined `304.0 × 131.3 mm` panel PCBs (`0/0/0` unwaived KiCad DRC) to match the `-2.5 X, +4.0 Y` alpha shift and straight diagonal bottom-outer chamfer (`Edge.Cuts` concentric with shell/cover), restored east-side RF fence GND vias along the south edge of `ANT_KEEPOUT` (`28` total fence vias, `7` east of `x = -10.0`), and widened condensed `SW_PWR1`/`TP*` (`0.80 mm`) and `J_BAT1` (`0.72 mm`) silkscreen text with zero silkscreen overlap.
- **2026-12-23** (Front-thumb 2-segment contour & matte-black PCB respin): Tightened the front-outer PCB `Edge.Cuts` to a 2-segment convex thumb arc `(-45.25, 2.5) → (-69.90, 7.43) → (-115.11, 20.78)` meeting the intact SW diagonal chamfer (exact `2.50 mm` parallel inset from the tightened shell; all 4 magnet notches, 6 registration holes, and all PG1316S/diode pads untouched at `>= 1.05 mm` clearance), updated panel breakaway tabs `MB_B3` (`±54.0, 4.25`) and `MB_OB` (`±92.5, 14.10`) onto Seg 1 / Seg 2 (`>= 3.68 mm` SMT clearance across all 22 roots / 88 holes), and switched the PCB stackup & JLCPCB order spec from green to **matte black soldermask** (`ENIG`, white silkscreen) across Left, Right, Panel, and the 3D preview.

## Firmware

- **2026-12-15** (`8302d07`): S140 v6.1.1 with the app at `0x26000`. Provision over SWD once, then update over UF2.
- **2026-12-15** (`063350e`): Folding (a 600 ms Hall hold) enters soft-off; unfolding wakes. #53 moves this to stock ZMK `&soft_off` and drops the `HALL_OFF` folio override.
- **2026-12-16** (#24): Request 250 mA after USB configuration.
- **2026-12-16** (#29): Keep RC-clock and left-only builds for isolating crystal and cable faults.

## Manufacturing

- **2026-12-15** (`06e8d3b`): Single top-side assembled panel with both halves.
- **2026-12-16** (#18, #19): Paste on all four USB shell stakes; still reinforce them by hand.
- **2026-12-17** (#41): All 20 panel bridges 5.00 mm wide (JLCPCB perforated-tab minimum).
- **2026-12-17** (#34, #48): Switch part `C48887637`, pre-ordered through Parts Manager; confirm fit on samples or first articles.
- **2026-12-17** (#52): Commit only one Gerber ZIP per board and panel.
- **2026-12-17** (#51): The verifier keeps only checks on real KiCad, Gerber and STL outputs. Fits between parts must hold 0.15 mm of clearance, so a part printed 0.15 mm fat still clears. Analytical cable, stress and safety-factor models are gone; a cycled hinge coupon replaces them.

## Enclosure

- **2026-12-15** (`8302d07`): Separate the Hall trigger magnet from the four closure magnet pairs.
- **2026-12-16** (#20, #23): 30 mm Type A FFC with 6 mm stiffeners, ZIFs at X ±11.80 to keep it short. Model the open arch separately from the fold.
- **2026-12-16** (`d1f2fa9`, #26): Spill-proofing is a core goal: connector hoods, captive gaskets, spill dams and recessed feet. The cable shroud was removed because it could not be supported.
- **2026-12-16** (#29): Protected 302030 pack only; six heat-staked posts per half.
- **2026-12-17** (#33): Split filament hinge pins in flared teardrop bores, with blind inner stops.
- **2026-12-17** (#33, #35): Print-in-place AUX buttons with dovetailed 95A TPU bellows are the default; loose hats remain as a single-material option.
- **2026-12-17** (#38): Wrap-around covers with nine snaps per side, clamping TPU key covers underneath.
- **2026-12-17** (#51, decided): Remove the spine lap lock. Feature clearances and margins have a 0.2 mm floor; anything smaller is not meaningful.
- **2026-12-20** (flat bottom): Remove the 0.45 mm bridged bottom rubber-foot wells (no scribes or recesses) so both shell undersides print as a flat, uninterrupted 1.10 mm PETG floor ready for stick-on silicone, Poron, mouse-grip tape or Bumpon feet.
- **2026-12-20** (spine lap-lock removal): Remove the spine lap-lock bar (`fold60_lap_lock.stl`), spine pocket cutouts, and right-shell underside stow dock, leaving solid spines and a 100% solid flat right underside (13 → 12 STLs).
- **2026-12-20** (tight fits & preview cleanup): Widen sub-0.20 mm CAD clearances to the 0.20 mm floor while preserving spill-proofing and print-in-place AUX buttons: continuous open-field TPU keycover underside (`0.079 → 0.210 mm` around caps, `0.000 mm³` collision at rest, depressed, and `±0.15 mm` XY offset, `0.20 mm` keywell slip), shrunken magnet boss/shelf/skirt/clamp radii (`3.20/3.25/3.40 mm`, `1.05 mm` boss wall, `+0.305 mm` TPU clamping overlap, `0.0000 mm²` top-down daylight at `MAG(±104, 105)`), `0.20 mm` left PCB port-tab drop-in (rounded `SW_PWR1` tab matching `Edge.Cuts`), `Ø1.80 mm` heat-stake pins (`0.20 mm` radial in `Ø2.20 mm` NPTH), `0.20 mm` USB-C gasket interference/recess/roof clearances (`0.60 mm` 3-layer roof, `0.69 mm` east/west hood walls with lower west sealing leg to `z = 2.25 mm`) and `PWR_HOOD` U-slot clearance, `+0.20 mm` PIP AUX plunger dead-travel margin with `0.28 mm` TPU hub/flange and `0.20 mm` hat-mode radial/float clearances. Keep `Ø2.00 mm` teardrop hinge pin bores as a documented zero-slop transitional fit for `Ø1.75 mm` filament (`0.121 mm` radial on both bores after removing the outer countersink overlap pinch, `0.933 mm` crown wall). Replace stale `MCP23017` and 6-pin `AFA07` preview solids in `cad/fold60.scad` with the passive right half and 14-pin `AFC07-S14FCC-00` connectors.
- **2026-12-20** (wrap-around divider & diagonal bottom-outer chamfer): Split each wrap-around top cover into separate framed Alpha and Thumb keywells separated by a solid `3.12 mm` PETG divider bar (~7–9 perimeters at `0.4 mm` nozzle / `0.20 mm` Arachne) retaining a monolithic two-well TPU waterproof keycover underneath (`0.095 mm` nominal baffle/overlap clearance under the rigid divider rather than positive compression, `>= 0.20 mm` horizontal skirt overlap, `0.0000 mm²` top-down daylight aperture, and `0.2104 mm` centered dome-to-cap clearance with zero CAD collisions at rest, `-1.80 mm` depressed, `±0.15 mm` diagonal, and `±0.20 mm` axial offsets). Trim the unused bottom-outer corner below `t0 → c0_r3_bot` with a straight diagonal chamfer (zero concave step) mirrored 1:1 across shell, cover, perimeter gasket, and PCB `Edge.Cuts`.
- **2026-12-23** (Option C front-thumb tightening & hardened front TPU retention): Tightened the front-outer shell contour beneath `t0..t2` to a 2-segment convex arc `(-45.5, 0.0) → (-70.5, 5.0) [11.31°] → (-116.2, 18.5) [16.46°]` meeting the intact SW diagonal chamfer (`-3.34 mm / -80%` dead apron at `t0`, `-2.02 mm / -64%` at `t1`, `-1.91 mm / -61%` at `t2`, keeping `>= 1.56 mm` solid front PETG rim and all magnets/reg pins/snaps untouched). Replaced the `42.3 mm` `t3..t4`-only groove and hollow `0.64 mm` TPU skirt with Option C (Hybrid): a continuous `95 mm` 45° shell locking groove (`0.555 mm` deep, `>= 1.002 mm` outer PETG wall behind) extending past both `t0`-West and `t4`-East ramp feet, a `<= 39.35°` inverted-print solid `>= 1.353 mm` captive TPU retention bead (`>= 0.783 mm` continuous vertical neck even beside the tilted `S28` corner, `0.520 mm` positive undercut, `38°` anti-jam insertion nose), and overlapping `45°` rigid PETG wrap-around cover corner brows trapping both tapered bead ends with `0.0000 mm²` ramp-foot daylight while keeping the ergonomic `z = 5.10 mm` low chamfered thumb dip (`8.5–11.5×` CalculiX conservative pull-out gain at `E = 15 MPa, μ = 0.25`; `0` overhang walls / `0` bridges in OrcaSlicer 2.5.3 `--strict` at `0.08 mm` LH).
