# Building fold60

Order, print, flash and assemble. Bench tests and the order remarks are in the [bring-up checklist](bringup.md).

## Order the PCBA

Upload these three files together, from one revision, for the combined panel:

| Upload | Contents |
|---|---|
| [Panel Gerbers and drills](../fab/fold60_panel_gerbers.zip) | 11 files, including top paste and both drill sets |
| [Panel BOM](../fab/fold60_panel_bom.csv) | 30 distinct part numbers |
| [Panel CPL](../fab/fold60_panel_cpl.csv) | 178 placements, all top side |

Select Panel by Customer, two designs, two layers, 1.0 mm FR-4, 1 oz copper, green mask, ENIG (explicitly), Remove Order Number and Standard top-side assembly. The panel is 304.0 × 131.3 mm.

1. Pre-order the bare Kailh PG1316S `CPG1316S01D02-01` (`C48887637`) in JLCPCB Parts Manager. Allow 62 per panel plus 15–20% spares. Reserve the E73 modules too.
2. Compare the placement viewer with the [CPL reference](../renders/pcba_cpl_check.png) and [routed panel](../renders/pcb_panel_routed.png).
3. Paste the [order remarks](bringup.md#order-remarks) into the job.
4. Check substitutions against the BOM before approving. Plan to reinforce the four USB shell stakes by hand.

## Supply separately

* 62 square Kailh 1U caps for PG1316S (e.g. `BSPG1316S-06003`), at most 16.25 × 16.25 mm.
* One protected 302030 LiPo, 4.20 V, rated for at least 75 mA charging. The finished pack must fit 20 × 32 × 3 mm. Two-pin 1 mm JST-SH plug. **Pin 1 is ground, pin 2 is positive; there is no reverse-polarity protection.** Meter it before connecting.
* The hinge FFC: 14 conductors on 0.5 mm pitch, Type A (same-face contacts), 30 mm long (keep it within 30.00–30.25 mm; a 30.5 mm cable can brush the shell floor near 68° of fold), dynamic-flex, with stiffeners. It fits JUSHUO AFC07-S14FCC-00 ZIFs (bottom contact): 0.30 mm thick at the contacts, stiffeners per the AFC07 drawing.
* 1.75 mm nonmetallic filament for the two hinge pins (Ø2.00 mm teardrop bores use a deliberate zero-slop transitional fit; ream lightly with a 1.8–2.0 mm bit if needed), plus a clear PETG stub for the charge light.
* Nine Ø4 × 2 mm N52 magnets (eight for closure, one for the fold sensor), plus optional stick-on silicone, Poron, mouse-grip tape or Bumpon feet (the shell bottoms are flat with no recessed foot wells).
* An SWD probe with Nordic CTRL-AP support, a multimeter and a current-limited supply.

## Print

Use the [print plates](../stls/) at 100% in their exported orientations. Print with nonconductive PETG, 0.4 mm nozzle, **0.20 mm layer height and Arachne wall generator** (required for covers, the co-printed AUX seal, and TPU keycovers so the 0.60 mm USB-C cover roof, 0.45 mm TPU perimeter walls, and 0.46 mm bellows print cleanly; use 5 bottom solid layers if full solid density across the 1.10 mm shell floor is desired). Avoid conductive or carbon-filled material near the antenna.

Rigid parts: `fold60_left_shell.stl`, `fold60_right_shell.stl`, `fold60_left_cover.stl`, `fold60_right_cover.stl`.

**AUX buttons (print-in-place, default).** Import `fold60_right_cover.stl` together with `fold60_tpu_aux_seal.stl` as one multipart object; keep their shared origin. Assign PETG to the cover and dry 95A TPU to the seal. Slice at **0.20 mm layer height with Arachne** in OrcaSlicer/PrusaSlicer (or fine mesh resolution in CuraEngine: max resolution 0.05 mm, max deviation 0.01 mm).

**AUX buttons (loose hats, single material).** Export the alternate cover and print it with `fold60_aux_buttons.stl` in PETG:

```sh
openscad -D 'MODE="stl_right_cover"' -D 'AUX_BTN_MODE="hat"' \
  -o build/hat/right_cover.stl cad/fold60.scad
```

**Spill-proofing (TPU).** The perimeter gaskets, USB gasket, port plug and the two key covers (`fold60_tpu_*`) seal the shell. The key covers sit under the rigid covers. Check thin-wall continuity in the slicer and full key travel with real caps. None of this is certified water resistance yet.

## Firmware

Build the targets in [`zmk/build.yaml`](../zmk/build.yaml) with board `fold60_e73//zmk`. From a ZMK West workspace, with `FOLD60` set to this checkout and `APP` to the ZMK app directory:

```sh
west build -p always -s "$APP" -d build/fold60-studio -b fold60_e73//zmk \
  -S studio-rpc-usb-uart -- -DSHIELD=fold60 \
  -DZMK_EXTRA_MODULES="$FOLD60" -DCONFIG_ZMK_STUDIO=y
```

Program the bootloader over SWD **before enclosing the board**; the shell covers the pads. Read [B-4](bringup.md#b-4) first: unlocking can erase flash irreversibly. Use only the S140 v6.1.1 UF2 bootloader (application at `0x26000`). After that, double-tap reset to mount `NICENANO` and copy `zmk.uf2`.

The [default keymap](../zmk/boards/shields/fold60/fold60.keymap) is Hands Down Neu with Arensito symbols. **Minus + Tab + Esc** enters the bootloader; **Tab + Esc + Left Shift** unlocks Studio.

Folding for 600 ms enters soft-off; opening the lid or plugging USB (VBUS rising edge) wakes it from System OFF, not keypresses. If the lid is open at the moment soft-off arms, the board reboots and stays on. One known gap: if the board is folded within 600 ms of the 15-minute idle-sleep timeout, it idle-sleeps without Hall wake. A keypress usually wakes it, but if a left-half key was also pressed while it went to sleep, only right-half keys will. With the right half disconnected, only the left keys wake it.

Boards that had layer edits saved in ZMK Studio on the old 7-layer keymap should be flashed with `fold60-settings_reset` first, because the keymap now has 6 layers. This also clears Bluetooth bonds, so re-pair afterwards.

## Assemble

1. Run [B-1 to B-12](bringup.md) with both boards accessible.
2. Dry-fit shells, posts, plug and pack. Remove all power before forming plastic.
3. Fit the hinge pins. With power disconnected, seat the FFC contacts down and close both latches. **Never insert or remove a live cable.**
4. Fit magnets, light pipe, pack, caps, AUX buttons and TPU parts. Engage every snap and test every key.
5. Finish B-13 and B-14, including at least 1,000 monitored fold cycles.

## Check or regenerate

```sh
python3 -m pip install shapely pyyaml pillow trimesh manifold3d numpy networkx scipy rtree
bash scripts/check.sh
```

Regenerating overwrites design outputs, so use a disposable checkout. Routing needs KiCad 10 (`pcbnew`), Java and Freerouting.

```sh
npx --yes ergogen@4.1.0 ergogen -o ergogen/output -d
python3 scripts/route_pcbs.py
python3 scripts/panelize_pcba.py
python3 scripts/build_ipad_tester.py
bash scripts/check.sh
```
