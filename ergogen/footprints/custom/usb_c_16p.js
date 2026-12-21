// HRO TYPE-C-31-M-12 (LCSC C165948) — 16-Pin USB 2.0 Type-C Right-Angle Receptacle
// Exact land pattern transcribed from official KiCad 10 library:
//   Connector_USB.pretty/USB_C_Receptacle_HRO_TYPE-C-31-M-12.kicad_mod
//   - Body: 8.94 x 7.30 x 3.21 mm tall (y = [-3.65, +3.65], mouth at +Y = +3.65)
//   - Paired pads merged cleanly (A1B12=GND, A4B9=VBUS, B4A9=VBUS, B1A12=GND) for 0 DRC overlap!
//   - 2x NPTH alignment pegs (+/-2.89, -2.60) enlarged to drill 0.85 mm (0.175 mm nominal radial margin on Ø0.50 mm
//     plastic pegs, clearing 0.103 mm EasyEDA peg offset while keeping 0.298 mm hole-to-copper margin) + 4x oval PTH shield stakes (+/-4.32, -3.13/+1.05)
//   - KiCad classifies the mixed pad set as through_hole. The JLCPCB CPL still places the connector on Top.
//   - Shield stakes carry 1:1 F.Paste apertures (pin-in-paste) for top-side reflow; verify barrel fill with CAM
//   - At Ergogen rotate = 180, mouth faces +Y (rear perimeter y = 109.0)!
module.exports = {
    params: {
        designator: 'J_USB',
        side: 'F',
        GND:  { type: 'net', value: 'GND' },
        VBUS: { type: 'net', value: 'VBUS' },
        CC1:  { type: 'net', value: 'USB_CC1' },
        CC2:  { type: 'net', value: 'USB_CC2' },
        DP:   { type: 'net', value: 'USB_DP_RAW' },
        DN:   { type: 'net', value: 'USB_DN_RAW' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        return `
    (footprint "custom:USB_C_HRO_TYPE-C-31-M-12"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr through_hole)
        (property "Reference" "${p.ref}"
            (at 0 0 ${r})
            (layer "${s}.SilkS")
            (effects (font (size 1 1) (thickness 0.15)))
        )
        (property "Value" "TYPE-C-31-M-12"
            (at 0 5.1 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.8 0.8) (thickness 0.12)))
        )
        (fp_rect (start -5.32 -5.27) (end 5.32 4.15) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -4.47 -3.65) (end 4.47 3.65) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -4.7 -1.9) (end -4.7 0.1) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -4.7 2.0) (end -4.7 2.45) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -4.7 2.45) (end 4.7 2.45) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start 4.7 -1.9) (end 4.7 0.1) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start 4.7 2.0) (end 4.7 2.45) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))

        (pad "" np_thru_hole circle (at -2.89 -2.60 ${r}) (size 0.85 0.85) (drill 0.85) (layers "*.Cu" "*.Mask"))
        (pad "" np_thru_hole circle (at  2.89 -2.60 ${r}) (size 0.85 0.85) (drill 0.85) (layers "*.Cu" "*.Mask"))

        (pad "A1B12" smd roundrect (at -3.25 -4.045 ${r}) (size 0.6 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.GND.str})
        (pad "A4B9"  smd roundrect (at -2.45 -4.045 ${r}) (size 0.6 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.VBUS.str})
        (pad "B8"    smd roundrect (at -1.75 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035))
        (pad "A5"    smd roundrect (at -1.25 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.CC1.str})
        (pad "B7"    smd roundrect (at -0.75 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.DN.str})
        (pad "A6"    smd roundrect (at -0.25 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.DP.str})
        (pad "A7"    smd roundrect (at  0.25 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.DN.str})
        (pad "B6"    smd roundrect (at  0.75 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.DP.str})
        (pad "A8"    smd roundrect (at  1.25 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035))
        (pad "B5"    smd roundrect (at  1.75 -4.045 ${r}) (size 0.3 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.CC2.str})
        (pad "B4A9"  smd roundrect (at  2.45 -4.045 ${r}) (size 0.6 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.VBUS.str})
        (pad "B1A12" smd roundrect (at  3.25 -4.045 ${r}) (size 0.6 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_mask_margin 0.035) ${p.GND.str})

        (pad "SH" thru_hole oval (at -4.32 -3.13 ${r}) (size 1.0 2.1) (drill oval 0.6 1.7) (layers "*.Cu" "${s}.Paste" "*.Mask") ${p.GND.str})
        (pad "SH" thru_hole oval (at -4.32  1.05 ${r}) (size 1.0 1.6) (drill oval 0.6 1.2) (layers "*.Cu" "${s}.Paste" "*.Mask") ${p.GND.str})
        (pad "SH" thru_hole oval (at  4.32 -3.13 ${r}) (size 1.0 2.1) (drill oval 0.6 1.7) (layers "*.Cu" "${s}.Paste" "*.Mask") ${p.GND.str})
        (pad "SH" thru_hole oval (at  4.32  1.05 ${r}) (size 1.0 1.6) (drill oval 0.6 1.2) (layers "*.Cu" "${s}.Paste" "*.Mask") ${p.GND.str})
    )
        `;
    }
};
