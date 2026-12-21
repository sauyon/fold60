// Official KiCad IPC SOT-23-6 Footprint (for ST USBLC6-2SC6 C7519 USB ESD Protection)
module.exports = {
    params: {
        designator: 'IC',
        value: 'USBLC6-2SC6',
        side: 'F',
        P1: { type: 'net', value: '' },
        P2: { type: 'net', value: '' },
        P3: { type: 'net', value: '' },
        P4: { type: 'net', value: '' },
        P5: { type: 'net', value: '' },
        P6: { type: 'net', value: '' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        const netStr = n => (n && n.name && n.name.length > 0) ? n.str : '';
        return `
    (footprint "custom:SOT-23-6"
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
        (fp_rect (start -2.05 -1.70) (end 2.05 1.70) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -0.80 -1.45) (end 0.80 1.45) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -0.80 -1.55) (end 0.80 -1.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -0.80  1.55) (end 0.80  1.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_circle (center -1.80 -1.55) (end -1.60 -1.55) (stroke (width 0.3) (type solid)) (fill solid) (layer "${s}.SilkS"))

        (pad "1" smd roundrect (at -1.1375 -0.95 ${r}) (size 1.325 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P1)})
        (pad "2" smd roundrect (at -1.1375  0.00 ${r}) (size 1.325 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P2)})
        (pad "3" smd roundrect (at -1.1375  0.95 ${r}) (size 1.325 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P3)})
        (pad "4" smd roundrect (at  1.1375  0.95 ${r}) (size 1.325 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P4)})
        (pad "5" smd roundrect (at  1.1375  0.00 ${r}) (size 1.325 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P5)})
        (pad "6" smd roundrect (at  1.1375 -0.95 ${r}) (size 1.325 0.6) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${netStr(p.P6)})
    )
        `;
    }
};
