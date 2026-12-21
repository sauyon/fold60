// Official KiCad IPC SOD-323 / SOD-323F Diode Footprint (for Nexperia PMEG6010CEJ,115 C406049 60V 1A/7A/10A Low-Leakage Schottky)
// Pin 1 = Cathode (K, left -X = -1.125), Pin 2 = Anode (A, right +X = +1.125) -> matches EasyEDA C406049 (SOD-323F -RD) at 0.0 deg!
// Widened pads: 0.80 x 0.65 mm @ +/-1.125 mm (3.05 mm outer span) for full toe fillets on 2.3..2.7 mm flat-lead SOD-323F!
// Paste pulled back -0.10 mm/side -> 0.60 x 0.45 mm (~0.267 mm^2/pad, ~54% of copper) toward Nexperia SOD-323F
// reflow land 0.50 x 0.50 mm (0.25 mm^2) paste to limit float/skew; copper unchanged.
module.exports = {
    params: {
        designator: 'D',
        value: 'PMEG6010CEJ',
        side: 'F',
        K: { type: 'net', value: '' },
        A: { type: 'net', value: '' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        return `
    (footprint "custom:D_SOD-323"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 -1.45 ${r})
            (hide yes)
            (layer "${s}.SilkS")
            (effects (font (size 0.8 0.8) (thickness 0.15)))
        )
        (property "Value" "${p.value}"
            (at 0 1.45 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.6 0.6) (thickness 0.11)))
        )
        (fp_rect (start -1.80 -0.95) (end 1.80 0.95) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -0.85 -0.65) (end 0.85 0.65) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -1.80 -0.75) (end -1.80 0.75) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.80 -0.75) (end  0.90 -0.75) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.80  0.75) (end  0.90  0.75) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))

        (pad "1" smd roundrect (at -1.125 0 ${r}) (size 0.80 0.65) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_paste_margin -0.10) ${p.K.str})
        (pad "2" smd roundrect (at  1.125 0 ${r}) (size 0.80 0.65) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) (solder_paste_margin -0.10) ${p.A.str})
    )
        `;
    }
};
