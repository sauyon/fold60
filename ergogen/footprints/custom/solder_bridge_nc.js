// Normally-Closed Cut-Trace Solder Bridge (Nordic PPK2 Current Measurement Style)
// - Two 1.0 x 1.2 mm exposed F.Cu + F.Mask pads (NO F.Paste -> $0 BOM, board-only!)
// - Linked by a 0.20 mm cuttable F.Cu copper neck inside a native KiCad net_tie_pad_groups("1,2") footprint!
// - Cut neck with X-Acto to measure total battery current on BAT_SW; re-bridge with a tiny solder blob when done.
module.exports = {
    params: {
        designator: 'SB_BAT',
        label: 'PPK2_CUT',
        side: 'F',
        P1: { type: 'net', value: 'BAT_SW_IN' },
        P2: { type: 'net', value: 'BAT_SW' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        return `
    (footprint "custom:SolderBridge_2_NC_CutTrace"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr board_only exclude_from_pos_files exclude_from_bom)
        (net_tie_pad_groups "1,2")
        (property "Reference" "${p.ref}"
            (at 0 1.35 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.8 0.8) (thickness 0.12)))
        )
        (property "Value" "${p.label}"
            (at 0 -1.25 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.6 0.6) (thickness 0.1)))
        )
        (fp_rect (start -1.6 -0.85) (end 1.6 0.85) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (pad "1" smd roundrect (at -0.85 0 ${r}) (size 1.0 1.2) (layers "${s}.Cu" "${s}.Mask") (roundrect_rratio 0.2) ${p.P1.str})
        (pad "2" smd roundrect (at  0.85 0 ${r}) (size 1.0 1.2) (layers "${s}.Cu" "${s}.Mask") (roundrect_rratio 0.2) ${p.P2.str})
    )
        `;
    }
};
