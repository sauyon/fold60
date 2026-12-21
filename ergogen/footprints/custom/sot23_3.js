// Official KiCad IPC SOT-23 (3-pin) Footprint (rot_offset = 180.0 deg vs EasyEDA SOT-23-3 BR!)
//   - AO3401A (C15127 Basic):          P1 = Gate, P2 = Source, P3 = Drain
//   - XC6206P332MR-G (C5446 Basic):    P1 = GND (Torex 1 VSS), P2 = VOUT (Torex 2), P3 = VIN (Torex 3, lone pad)
//   - DRV5032FADBZR (C140921):         P1 = VCC, P2 = OUT (Push-Pull), P3 = GND
module.exports = {
    params: {
        designator: 'Q',
        value: 'AO3401A',
        side: 'F',
        P1: { type: 'net', value: '' }, // G
        P2: { type: 'net', value: '' }, // S
        P3: { type: 'net', value: '' }, // D
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        const netStr = n => (n && n.name && n.name.length > 0) ? n.str : '';
        return `
    (footprint "custom:SOT-23"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 -2.5 ${r})
            (hide yes)
            (layer "${s}.SilkS")
            (effects (font (size 0.8 0.8) (thickness 0.15)))
        )
        (property "Value" "${p.value}"
            (at 0 2.1 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.7 0.7) (thickness 0.12)))
        )
        (fp_rect (start -1.92 -1.70) (end 1.92 1.70) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -0.65 -1.45) (end 0.65 1.45) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -0.65 -1.55) (end 0.65 -1.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -0.65  1.55) (end 0.65  1.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_circle (center -1.70 -1.55) (end -1.50 -1.55) (stroke (width 0.3) (type solid)) (fill solid) (layer "${s}.SilkS"))

        (pad "1" smd roundrect (at -0.9375 -0.95 ${r}) (size 1.475 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P1)})
        (pad "2" smd roundrect (at -0.9375  0.95 ${r}) (size 1.475 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P2)})
        (pad "3" smd roundrect (at  0.9375  0.00 ${r}) (size 1.475 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P3)})
    )
        `;
    }
};
