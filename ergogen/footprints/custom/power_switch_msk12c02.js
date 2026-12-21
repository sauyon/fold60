// Shou Han MSK12C02 (LCSC C431540) — SPDT Right-Angle SMD Slide Power Switch
// Exact land pattern transcribed from official KiCad 10 library:
//   Button_Switch_SMD.pretty/SW_SPDT_Shouhan_MSK12C02.kicad_mod
//   - Body: 6.70 x 2.80 x 1.80 mm tall, actuator extends +1.40 .. +2.85 mm toward +Y (KiCad)
//   - At Ergogen rotate = 180, actuator protrudes toward +Y (rear perimeter y = 109.0)!
//   - Wired as <= 42 uA MBB-proof SPDT logic switch driving soft-start high-side P-FET Q_SW1 (AO3401A):
//     Pin 1 = OFF throw (SW_PWR_OFF -> 100k R_SW_PU1 -> BAT_P), Pin 2 = Common (SW_GATE),
//     Pin 3 = ON throw (SW_PWR_ON -> 100k R_SW_PD1 -> GND), C_SW_G1 (100 nF) across SW_GATE <-> BAT_P (tau = 10 ms)
//   - 2x Ø0.95 mm NPTH locating-post holes (+0.10 mm over the KiCad lib Ø0.85 for the Ø0.75±0.10 posts: reduces offset
//     sensitivity; still align posts to NPTH in CAM, as 0.125 mm exceeds the 0.10 mm nominal radial margin)
module.exports = {
    params: {
        designator: 'SW_PWR',
        side: 'F',
        P1:  { type: 'net', value: 'SW_PWR_OFF' }, // OFF throw (East, 100k -> BAT_P)
        P2:  { type: 'net', value: 'SW_GATE' },    // Common (Q_SW1 Gate + C_SW_G1)
        P3:  { type: 'net', value: 'SW_PWR_ON' },  // ON throw (West, 100k -> GND)
        GND: { type: 'net', value: 'GND' },        // Shield tabs
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        const netStr = n => (n && n.name && n.name.length > 0) ? n.str : '';
        return `
    (footprint "custom:SW_SPDT_Shouhan_MSK12C02"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (hide yes)
            (at 0 -2.3 ${(r + 180) % 360})
            (layer "${s}.SilkS")
            (effects (font (size 1 0.80) (thickness 0.15)))
        )
        (property "Value" "MSK12C02"
            (at 0 3.5 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.8 0.8) (thickness 0.12)))
        )
        (fp_rect (start -3.35 -1.40) (end 3.35 1.40) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start 0.15 1.40) (end 0.15 2.85) (stroke (width 0.10) (type solid)) (layer "${s}.Fab"))
        (fp_line (start 0.15 2.85) (end 1.45 2.85) (stroke (width 0.10) (type solid)) (layer "${s}.Fab"))
        (fp_line (start 1.45 1.40) (end 1.45 2.85) (stroke (width 0.10) (type solid)) (layer "${s}.Fab"))
        (fp_line (start -3.45 -0.4) (end -3.45 0.4) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start 3.45 -0.4) (end 3.45 0.4) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.6 -1.5) (end 0.1 -1.5) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_text user "<- OFF | ON ->" (at 0.0 -3.35 ${(r + 180) % 360}) (layer "B.SilkS") (effects (font (size 1 0.80) (thickness 0.15)) (justify mirror)))

        (fp_rect (start -4.45 -2.85) (end 4.45 3.1) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (pad "" np_thru_hole circle (at -1.5 0 ${r}) (size 0.95 0.95) (drill 0.95) (layers "*.Cu" "*.Mask"))
        (pad "" np_thru_hole circle (at  1.5 0 ${r}) (size 0.95 0.95) (drill 0.95) (layers "*.Cu" "*.Mask"))

        (pad "1" smd roundrect (at -2.25 -1.95 ${r}) (size 0.6 1.3) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P1)})
        (pad "2" smd roundrect (at  0.75 -1.95 ${r}) (size 0.6 1.3) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P2)})
        (pad "3" smd roundrect (at  2.25 -1.95 ${r}) (size 0.6 1.3) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P3)})

        (pad "SH" smd roundrect (at -3.675 -1.1 ${r}) (size 1.05 0.7) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.GND)})
        (pad "SH" smd roundrect (at -3.675  1.1 ${r}) (size 1.05 0.7) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.GND)})
        (pad "SH" smd roundrect (at  3.675 -1.1 ${r}) (size 1.05 0.7) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.GND)})
        (pad "SH" smd roundrect (at  3.675  1.1 ${r}) (size 1.05 0.7) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.GND)})
    )
        `;
    }
};
