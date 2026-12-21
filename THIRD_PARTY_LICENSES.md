# Third-Party Licenses

This repository incorporates or adapts the following third-party components and references:

## Three.js (`tools/vendor/three/`)

* **Component:** Three.js r169 (`three.module.js`, `OrbitControls.js`, `STLLoader.js`)
* **Copyright:** Copyright © 2010-2024 three.js authors
* **License:** MIT License (full text in [`tools/vendor/three/LICENSE`](tools/vendor/three/LICENSE))

## Ceoloide Ergogen Footprints (`ergogen/footprints/ceoloide/mounting_hole_npth.js`)

* **Component:** `mounting_hole_npth.js` from the Ceoloide Ergogen footprints collection
* **Copyright:** Copyright (c) 2023 Marco Massarelli (@ceoloide)
* **License:** MIT License (`SPDX-License-Identifier: MIT`)

## KiCad Official Footprint Libraries

* **Files:**
  * `ergogen/footprints/custom/battery_jst_sh.js` (adapted from `Connector_JST.pretty/JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal.kicad_mod`)
  * `ergogen/footprints/custom/power_switch_msk12c02.js` (adapted from `Button_Switch_SMD.pretty/SW_SPDT_Shouhan_MSK12C02.kicad_mod`)
  * `ergogen/footprints/custom/reset_switch_ts1187a.js` (adapted from `Button_Switch_SMD.pretty/SW_Push_1P1T_XKB_TS-1187A.kicad_mod`)
  * `ergogen/footprints/custom/usb_c_16p.js` (adapted from `Connector_USB.pretty/USB_C_Receptacle_HRO_TYPE-C-31-M-12.kicad_mod`)
  * `ergogen/footprints/custom/passive_0603.js` (adapted from KiCad IPC 0603 / 1608 Metric SMD footprint)
  * `ergogen/footprints/custom/passive_0805.js` (adapted from KiCad IPC 0805 / 2012 Metric SMD footprint)
  * `ergogen/footprints/custom/sot23_3.js` (adapted from KiCad IPC SOT-23 3-pin footprint)
  * `ergogen/footprints/custom/sot23_5.js` (adapted from KiCad IPC SOT-23-5 footprint)
  * `ergogen/footprints/custom/sot23_6.js` (adapted from KiCad IPC SOT-23-6 footprint)
  * `ergogen/footprints/custom/crystal_3215.js` (adapted from KiCad SMD 3215 2-pin crystal footprint)
  * `ergogen/footprints/custom/diode_sod323.js` (adapted from KiCad IPC SOD-323 / SOD-323F diode footprint)
* **Scope:** Land patterns, silkscreen, and courtyard geometry adapted from the KiCad Official Footprint Libraries.
* **License:** Creative Commons Attribution-ShareAlike 4.0 International (CC-BY-SA-4.0) with the KiCad Library Exception (<https://gitlab.com/kicad/libraries/kicad-footprints/-/blob/master/LICENSE.md>, <https://www.kicad.org/libraries/license/>). These adapted `.js` footprint source files remain licensed under CC-BY-SA-4.0, separate from the root MIT project license; generated PCBs and Gerber/fabrication outputs incorporating them are covered by the KiCad Library Exception.

## Other Attributions & References

* **EasyEDA / LCSC footprint references:** `ergogen/footprints/custom/ffc_zif_14_05mm.js` (JUSHUO `AFC07-S14FCC-00`, LCSC `C38179`) and `ergogen/footprints/custom/e73_2g4m08s1c.js` (Ebyte `E73-2G4M08S1C`, LCSC `C356849`) align pad coordinates and origins to the corresponding EasyEDA LCSC reference footprints for 1:1 JLCPCB assembly placement.
* **Keymap layout concepts:** The default keymap in `zmk/boards/shields/fold60/fold60.keymap` is based on the Hands Down Neu layout by Alan Reiser and Arensito symbol-layer concepts by Håkon Hallingstad.
