// JST SH SM02B-SRSS-TB — 2-Pin 1.0 mm Pitch Side-Entry SMD Battery Connector
// Exact land pattern transcribed from official KiCad library:
//   Connector_JST.pretty/JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal.kicad_mod
//   - Height above PCB: 2.95 mm (clears z=5.80 mm cover underside by +0.55 mm!)
//   - Pure SMD (zero THT leads protruding on B.Cu)
//   - Mouth opens toward +Y in KiCad (at Ergogen rotate=180, opens toward +Y toward LiPo!)
module.exports = {
    params: {
        designator: 'J_BAT',
        side: 'F',
        BAT_N: { type: 'net', value: 'GND' },
        BAT_P: { type: 'net', value: 'BAT_P' },
    },
    body: p => {
        const s = p.side;
        return `
    (footprint "custom:JST_SH_SM02B-SRSS-TB"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 0 ${p.r})
            (layer "${s}.SilkS")
            (effects (font (size 1 0.72) (thickness 0.15)))
        )
        (property "Value" "SM02B-SRSS-TB"
            (at 0 3.95 ${p.r})
            (layer "${s}.Fab")
            (effects (font (size 0.8 0.8) (thickness 0.12)))
        )
        (fp_rect (start -2.9 -3.28) (end 2.9 3.28) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -2.0 -1.675) (end 2.0 2.575) (stroke (width 0.1) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -2.11 -1.785) (end -1.06 -1.785) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -2.11 0.715) (end -2.11 -1.785) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.06 -1.785) (end -1.06 -2.775) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -0.94 2.685) (end 0.94 2.685) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start 2.11 -1.785) (end 1.06 -1.785) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start 2.11 0.715) (end 2.11 -1.785) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_text user "1:-" (at -1.4 -4.05 ${p.r}) (layer "${s}.SilkS") (effects (font (size 1 0.95) (thickness 0.15))))
        (fp_text user "2:+" (at  1.4 -4.05 ${p.r}) (layer "${s}.SilkS") (effects (font (size 1 0.95) (thickness 0.15))))
        (fp_text user "CHK POL" (at 0.55 4.2 ${p.r}) (layer "${s}.SilkS") (effects (font (size 1 0.8) (thickness 0.15))))
        (pad "1" smd roundrect (at -0.5 -2.0 ${p.r}) (size 0.6 1.55) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.BAT_N.str})
        (pad "2" smd roundrect (at  0.5 -2.0 ${p.r}) (size 0.6 1.55) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.BAT_P.str})
        (pad "MP" smd roundrect (at -1.8 1.875 ${p.r}) (size 1.2 1.8) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.21))
        (pad "MP" smd roundrect (at  1.8 1.875 ${p.r}) (size 1.2 1.8) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.21))
    )
        `;
    }
};
