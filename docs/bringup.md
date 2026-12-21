# fold60 v0.8 · Order and first-article sheet

Revision __________  Panel/serial __________  Technician __________  Date __________

Switch lot __________  FFC lot __________  Pack and protection __________  Firmware __________

Print this sheet with the [placement drawing](../renders/pcba_cpl_check.png). Attach readings, scope captures and deviations to the serial number. Mark skipped tests explicitly. Stop on any unexplained failure. Pin numbers and limits come from the board files at this revision; see the [design log](../DESIGN_LOG.md) for the decisions behind them.

## Before authorizing a pilot

- [ ] Pre-order bare Kailh `CPG1316S01D02-01` (`C48887637`). Parts Manager holds the reel for assembly. Use separately sourced samples or first-article boards to confirm the expected 35 gf feel, peg and terminal positions, cap size and seating over a 0.77 mm diode stack. The listing lacks a datasheet and attributes. Confirm cleaning restrictions and reflow profile.
- [ ] Confirm all 20 bridges are 5.00 mm wide with 22 perforated roots and 88 recessed 0.50 mm drills on 1.05 mm centers. Check the 3 mm center slot. Confirm carrier and cutting method.
- [ ] Match the [three uploads](build.md#order-the-pcba) to one revision. Check ENIG, green, 1.0 mm board, 1 oz copper, customer panel, two designs, Standard Top, 30 unique parts and 178 placements. Reserve E73, switch and critical power parts.
- [ ] Check the E73 antenna faces the rear, all 43 lands line up, both FFC mouths face the hinge and the USB and slide pegs line up. Inspect U_LDO1, U_HALL1, Q_SW1, Q_PWR1 and Q_INR1 at 180°, Q_CHG1 at 0° (pins 1 and 2 face the E73), D_PWR1, D_CHG1 and D_INR1 (cathode to INR_GATE) at 0°, all other cathodes and pin-one marks, and switch chevrons.
- [ ] Verify RB520S-30 `C7502701` at all 66 matrix positions. Use each footprint angle with zero offset. Check PMEG6010CEJ `C406049` pad 1 to VSYS, 0.60 × 0.45 mm paste on 0.80 × 0.65 mm lands and a minimum 0.130 mm USB mask web in the submitted artwork.
- [ ] Check F_USB1 → Q_INR1 → C_CHG1, `R_VBUS1` → `C_VBM1` (4.7 µF) on the E73 VBUS branch, both 22 µF 25 V 0805 charger capacitors and the 100 nF `C_ESD1` at U_ESD1. Confirm `R_PROG1` is 15 kΩ, `R_INR1` and `R_CHGEN1` are 1 MΩ and `Q_CHG1` is an AO3400A.
- [ ] Confirm the shop can follow all five instructions below. Keep general USB use and volume orders on hold pending the electrical, wake, mechanical and thermal tests.

## Order remarks

Copy these five lines into the PCBA special instructions once the supplier confirms the actual parts and process.

```text
1. 1.0 mm panel w/ large internal cutouts (304.0 x 131.3 mm): PLEASE USE A REFLOW CARRIER / PALLET during paste printing and reflow to prevent panel bow and preserve PG1316S & E73 coplanarity.
2. Kailh PG1316S (S1-S62, pre-ordered C48887637) are unsealed mechanical switches with PA66/LCP housings: USE NO-CLEAN SAC305 REFLOW PROFILE <= 240-245 C PEAK. STRICTLY NO WASHING, NO ULTRASONIC, NO SOLVENT CLEANING after reflow!
3. D1-D62 (SOD-523) intentionally sit inside the underside pocket of S1-S62 (PG1316S). PLACE D1-D62 FIRST BEFORE S1-S62.
4. DO NOT STACK populated boards face-to-face during handling or shipping (pack individually in ESD foam/trays to protect unsealed PG1316S scissor actuators).
5. Align component leads to copper pads and plastic locating pegs into NPTH holes on J_USB1 and SW_PWR1. Retain/overprint F.Paste on all four J_USB1 SH shield-stake slots (or reinforce B.Cu SH fillets if wave/hand solder is available).
```

## Bench sequence

**Disconnect USB, the pack, the probe and any powered fixture before changing wiring. Never insert, unlatch or remove the FFC under power.** OFF alone leaves the charger and USB path connected. Keep the cell clear of soldering, cutting and heat staking.

### B-1

- [ ] **Inspect and check resistance.** Complete full back-side solder fillets on all four `J_USB1` shield stakes. Check the barrel, locating pins, E73 coplanarity, switch seating and polarity marks. Inspect for bridges under magnification.

With all sources removed, no cable, capacitors discharged and slide OFF, measure to ground with a low-voltage ohmmeter. Record the range, red lead on the rail first, then reverse. Wait at least 30 seconds and until stable. Record any drift. Meter voltage, polarity and parallel semiconductor paths affect in-circuit readings.

| Rail | Expected path or range to ground | Forward / reverse |
|---|---|---|
| VBUS | `R_GATE1` alone is 10 kΩ ±1% (9.90–10.10 kΩ). Parallel paths may lower the reading. | ____ / ____ |
| VBUS_FUSED | No DC path in one direction (C_INR1 blocks DC and Q_INR1 is off). Reversed, the Q_INR1 body diode reaches VBUS and the 10 kΩ `R_GATE1` branch. | ____ / ____ |
| VBUS_RAW | The cold fuse to VBUS_FUSED and `R_VBUS1` (2.18–2.22 Ω) to the E73 VBUS pin. Check both parts directly. ESD diodes can conduct in one direction. | ____ / ____ |
| BAT_P | The charger, gate network and Q_SW1 remain connected. With no gate drive the meter may leave Q_SW1 off even with the slide ON. | ____ / ____ |
| BAT_SW | Two 1 MΩ ±1% resistors give a 1.98–2.02 MΩ branch in parallel with the FET path. | ____ / ____ |
| VSYS | Reservoir, LDO input and diode paths. Establish a settled range on a known-good unit, each polarity. | ____ / ____ |
| VCC33 | Logic, regulator output and decouplers. Left half only; the right half has no VCC33. Compare against a matching reference board. | ____ / ____ |

Check the slide separately at `SW_GATE`. OFF selects `R_SW_PU1` to BAT_P and ON selects `R_SW_PD1` to ground. Each resistor alone is 99–101 kΩ. Allow `C_SW_G1` to settle before reading. Return the slide to OFF.

Parallel paths can move in-circuit readings outside these component ranges. There is no measured reference interval yet for the semiconductor-loaded rails. Hold a persistent near-short in both directions, a missing expected path or unexplained differences for diagnosis. On a first article, inspect individual paths and document provisional ranges before applying limited power.

### B-2

- [ ] **Separate the boards.** Support both sides of each bridge and cut all 20 bridges with appropriate cutters or a nibbler. Never twist or snap the panel. Protect the 2.90 mm rib beside the battery opening. Trim nubs flush, remove debris, inspect edges and repeat B-1.

### B-3

- [ ] **Start on protected USB bench power.** Leave battery and cable out, slide OFF. Use a current-limited source and meter. At nominal 5 V input check VSYS around 4.6–4.8 V and VCC33 at 3.30 ± 0.07 V. Stop for excess current, heating, dropout or instability. Check charger behavior without a cell.

Record at least ten attaches, including long cables (≥2 m) and representative sources after the protected fixture passes. Scope the connector and E73 pin 27 together. Use short probe grounds. Keep running VBUS at the module within [4.35–5.5 V](https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/recommended_op_conditions.html) and transients strictly below the [5.8 V absolute maximum](https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/abs_max_ratings.html) with margin. Measure the Q_INR1 soft-start ramp (about 20 ms to 4.5 V; simulated peak 128 mA including the charger), D_PWR1 surge into C_LDO1, upstream attach charge, droop and cold start at 4.40 V at the connector. Pin 27 should stay within about 15–16 mV of the connector (2.2 Ω at about 7 mA), since it has its own branch. Repeat with firmware and loads in B-9.

Peak ______ V  Minimum running ______ V  Charge ______ µC  VCC33 ______ V

### B-4

- [ ] **Program the bare left board before closing the case.** The shell blocks `J_SWD1`. View the bottom copper with the rear edge up. Read the four Ø1.8 mm pads on 2.54 mm pitch left to right.

```text
rear edge ↑      SWDIO   SWCLK   3V3   GND
J_SWD1 pin         1       2      3     4
```

Use a 3.3 V compatible CMSIS-DAP/DAPLink or J-Link with Nordic CTRL-AP support. Use a single power source and common ground. Confirm whether the probe’s reference pin supplies power. Stock ST-Link V2 HLA cannot perform this unlock.

**Irreversible erase.** [pyOCD can automatically mass-erase protected targets on connection](https://pyocd.io/docs/security.html). Verify the target and permission to erase before attaching. Stop if any firmware, keys, provisioning or settings must be retained. The following is only for a blank or deliberately disposable module. Verify the bootloader file before erasing. S140 **v6.1.1 only**, application at `0x26000`. Never substitute v7.3.0.

```sh
pyocd erase -t nrf52840 --chip &&
  pyocd flash -t nrf52840 nice_nano_bootloader-0.9.2_s140_6.1.1.hex
```

### B-5

- [ ] **Check recovery and left input.** Double-tap `SW_RST1`. Confirm `NICENANO` mounts and copy the normal UF2 (with no FFC the right rows just read open). Check 31 keys and USB HID. Check the normal Studio descriptor separately, `bmAttributes=0xA0` and `bMaxPower=125` in 2 mA units. Test the left bootloader combo and reset access.

### B-6

- [ ] **Check the low-frequency crystal.** Test normal firmware advertising, bonding and reconnecting from cold and warm resets. If startup fails, compare the RC build. Investigate Y1 and its two 18 pF capacitors before accepting a crystal fault. The RC app cannot repair a bootloader that never starts.

### B-7

- [ ] **Join the halves without power.** Measure the 30 mm Type A cable and its stiffeners. Seat contacts down, squarely and evenly, and lock both latches. Continuity-test left pins 1–14 to right 14–1: GND, columns LC0–LC6 (right RC0–RC6), rows RR0–RR4, GND. Check adjacent shorts before applying power. Test all 31 right keys and the four buttons, and right-key wake from idle sleep.

### B-8

- [ ] **Check quick replug.** First attach is current-limited and mandatory: a short at `C_VBM1` or pin 27 puts about 11 W into the unfused `R_VBUS1`, beyond its pulse rating. Unplug and replug USB within 100–300 ms, ten times, with the cell connected. Scope VBUS at the connector and E73 pin 27. `D_INR1` clamps the Q_INR1 gate so the soft-start restarts; record the peak current and any droop on the host port.

Then scope 10–50 ms contact bounce and fast replugs on `VBUS_RAW` and pin 27. Simulation leaves 50–106 µC extra attach charge in this window, and a stiff 5.25 V source through a low-resistance inductive cable (about 3 µH, 0.10 Ω) can lift pin 27 to about 6.0 V for about 10 µs; a 0.5 µH cable stayed near 5.24 V. Record the pin 27 peak against the 5.8 V absolute maximum.

Bounce peak ______ V  Charge ______ µC

### B-9

- [ ] **Check battery and loaded USB.** Meter the separate protected plug. Confirm `J_BAT1.1 = GND` and `.2 = BAT_P`. Reverse polarity can damage the assembly. Confirm 4.20 V chemistry, at least 75 mA charge rating and margin for tolerances. Connect only with external power removed. Test battery-only and slide OFF, then use the protected charge fixture.

Verify the LED, nominal 66.7 mA constant current from the 15 kΩ setting, taper and termination near 4.20 V. Measure attach, unconfigured, configured, suspended and standalone charging with a discharged pack. Check against each source’s allowed current. On conventional USB 2.0 screen for 100 mA unconfigured, 250 mA configured as declared and 2.5 mA suspended (averaged over 1 s): suspend the host and check that the LED goes out, `Q_CHG1` gate (P0.05) reads 0 V and VBUS current settles below 2.5 mA, then that charging resumes on wake. On a wall charger the LED must stay on. Fold the board while the host is suspended: it soft-offs, the host should see a detach, and the LED comes back on. Repeat the 4.40 V low-line test under typing and BLE. Log E73 VBUS separately from VCC33. Monitor charger, resistor and pack temperatures, repeating after enclosure. Stop outside component or cell limits. A passing typing test alone cannot release USB.

### B-10

- [ ] **Check fold and wake.** With USB removed, hold a Ø4 × 2 mm target over the Hall sensor for more than 600 ms. Confirm System OFF, no key wake while folded and wake on removal. Repeat from 15-minute idle sleep. Open the lid about 0.7 s after folding and confirm the board reboots and stays on. Test left and right key wake while open and held inputs.

### B-11

- [ ] **Separate switched current from pack drain.** With all power removed, cut only the 0.20 mm `SB_BAT1` neck if equipped to restore it. Insert a current profiler in series and measure without USB. Targets at the bridge are about 7.8 µA folded, below 0.1 µA with slide OFF, and below 15 mA peak at default 0 dBm. Cycle the slide 20 times. Scope `SW_GATE` and BAT_SW_IN for a clean start on each cycle. The 100 kΩ and 100 nF gate network has a nominal 10 ms time constant. Expect about 42 µA initial contact current at 4.20 V. `Q_SW1` carries the load. Power down before restoring the bridge with solder and verify continuity.

Measure separately in series at the pack connector to include upstream charger leakage and gate control current. Pack protection’s own consumption and cell self-discharge require separate accounting. A bridge reading cannot establish storage life.

Bridge folded ______  OFF ______  Active peak ______  Pack lead OFF ______

### B-12

- [ ] **Optional radio experiment.** Keep 0 dBm and REG1 LDO for baseline. After B-1 through B-11 pass, test higher TX or DC/DC only on a bench unit with compatible module hardware. Capture ripple, stability and peak battery current through Q_SW1. Check against the pack and regulator limits. Record skipped experiments.

### B-13

- [ ] **Fit and cycle.** Dry-fit the finished 20 × 32 × 3 mm maximum pack at (−18, 68.4) without pressure. Remove it before heat work. Support and form all six stakes per half. Gauge the compact post at (±113.5, 104.5) separately. Fit Ø1.75 mm lower and upper pins for 31.2 and 49.5 mm bores. Preserve the 0.80 mm stops and form the outer heads flush. Exercise 0–180° for at least 1,000 cycles monitoring 14 conductors on a continuity fixture. Reject intermittent opens, rubbing, pulled latches or stiffener damage.

### B-14

- [ ] **Finish and inspect.** Check attraction of all four closure pairs and the separate Hall target. Fit all 62 caps, any skins under the covers, chosen buttons and gaskets. Engage nine snaps per side. Check full 1.80 mm travel, return, port fit, reset access and fold clearance. Confirm 14 mm shell closure without forced compression. Repeat radio, Hall and thermal tests. Record unresolved holds before signing.

Disposition __________________________  Evidence location __________________________
