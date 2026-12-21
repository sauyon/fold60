// Official KiCad IPC 0805 (2012 Metric) SMD Capacitor / Resistor Footprint
// Used for C_CHG1 & C_BAT1 (C45783, Samsung CL21A226MAQNNNE 22uF 25V X5R 0805 Basic, 10.71 uF typ @ 5.0 V / 12.3 uF typ @ 4.2 V)
// and R_VBUS1 (C2078808, Vishay CRCW08052R20FKEAHP 2.2 Ohm 1% 500 mW pulse-proof 0805).
module.exports = {
    params: {
        designator: 'C',
        hide_reference: false,
        value: '10uF_25V',
        side: 'F',
        P1: { type: 'net', value: '' },
        P2: { type: 'net', value: '' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        return `
    (footprint "custom:SMD_0805_2012Metric"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 -1.55 ${r})
            ${p.hide_reference ? '(hide yes)' : ''}
            (layer "${s}.SilkS")
            (effects (font (size 1 0.68) (thickness 0.15)))
        )
        (property "Value" "${p.value}"
            (at 0 1.50 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.6 0.6) (thickness 0.11)))
        )
        (fp_rect (start -1.65 -0.86) (end 1.65 0.86) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -1.00 -0.625) (end 1.00 0.625) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -0.35 -0.70) (end 0.35 -0.70) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -0.35  0.70) (end 0.35  0.70) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (pad "1" smd roundrect (at -0.95 0 ${r}) (size 1.00 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.P1.str})
        (pad "2" smd roundrect (at  0.95 0 ${r}) (size 1.00 1.45) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.P2.str})
    )
        `;
    }
};
