// Official KiCad SMD 3215 2-Pin Crystal Footprint (for Seiko Epson Q13FC13500004 C32346 32.768kHz, JLCPCB Basic)
module.exports = {
    params: {
        designator: 'Y',
        value: '32.768kHz',
        side: 'F',
        P1: { type: 'net', value: 'XL1' },
        P2: { type: 'net', value: 'XL2' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        return `
    (footprint "custom:Crystal_SMD_3215-2Pin"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 -1.65 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.8 0.8) (thickness 0.12)))
        )
        (property "Value" "${p.value}"
            (at 0 1.65 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.6 0.6) (thickness 0.11)))
        )
        (fp_rect (start -2.05 -1.15) (end 2.05 1.15) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -1.60 -0.75) (end 1.60 0.75) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -0.55 -0.95) (end 0.55 -0.95) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -0.55  0.95) (end 0.55  0.95) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))

        (pad "1" smd rect (at -1.25 0 ${r}) (size 1.0 1.8) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") ${p.P1.str})
        (pad "2" smd rect (at  1.25 0 ${r}) (size 1.0 1.8) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") ${p.P2.str})
    )
        `;
    }
};
