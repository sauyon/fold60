// XKB TS-1187A-B-A-B (LCSC C318884, JLCPCB Basic Part!) — 5.1 x 5.1 x 1.5 mm SMD Tactile Reset Switch
// Exact land pattern transcribed from official KiCad 10 library:
//   Button_Switch_SMD.pretty/SW_Push_1P1T_XKB_TS-1187A.kicad_mod
//   - Top pair (-3.0, -1.875) & (+3.0, -1.875) internally shorted -> Pin 1 (from)
//   - Bottom pair (-3.0, +1.875) & (+3.0, +1.875) internally shorted -> Pin 2 (to)
module.exports = {
    params: {
        designator: 'SW_RST',
        ref_x: 0,
        ref_y: 3.75,
        ref_rot: 0,
        side: 'F',
        from: { type: 'net', value: 'GND' },
        to:   { type: 'net', value: 'RST' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        return `
    (footprint "custom:SW_Push_XKB_TS-1187A"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at ${p.ref_x} ${p.ref_y} ${r + p.ref_rot})
            (layer "${s}.SilkS")
            (effects (font (size 1 0.85) (thickness 0.15)))
        )
        (property "Value" "TS-1187A-B-A-B"
            (at 0 3.4 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.8 0.8) (thickness 0.12)))
        )
        (fp_rect (start -3.75 -2.80) (end 3.75 2.80) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -2.55 -2.55) (end 2.55 2.55) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_circle (center 0 0) (end 1.0 0) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -1.3 -2.75) (end 1.3 -2.75) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.3  2.75) (end 1.3  2.75) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -2.75 -1.0) (end -2.75 1.0) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start  2.75 -1.0) (end  2.75 1.0) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))

        (pad "1" smd rect (at -3.0 -1.875 ${r}) (size 1.0 0.75) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") ${p.from.str})
        (pad "1" smd rect (at  3.0 -1.875 ${r}) (size 1.0 0.75) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") ${p.from.str})
        (pad "2" smd rect (at -3.0  1.875 ${r}) (size 1.0 0.75) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") ${p.to.str})
        (pad "2" smd rect (at  3.0  1.875 ${r}) (size 1.0 0.75) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") ${p.to.str})
    )
        `;
    }
};
