// JLCPCB Standard PCBA Fiducial Marker (1.0 mm copper pad + 2.0 mm solder mask clearance, NO paste)
module.exports = {
    params: {
        designator: 'FID',
        side: 'F',
    },
    body: p => {
        const s = p.side;
        return `
    (footprint "custom:Fiducial_1mm_Mask2mm"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr board_only exclude_from_pos_files exclude_from_bom)
        (property "Reference" "${p.ref}"
            (at 0 -1.5 ${p.r})
            (layer "${s}.Fab")
            (hide yes)
            (effects (font (size 0.6 0.6) (thickness 0.1)))
        )
        (property "Value" "Fiducial"
            (at 0 1.5 ${p.r})
            (layer "${s}.Fab")
            (hide yes)
            (effects (font (size 0.6 0.6) (thickness 0.1)))
        )
        (fp_circle (center 0 0) (end 1.25 0) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (pad "" smd circle (at 0 0 ${p.r}) (size 1.0 1.0) (layers "${s}.Cu" "${s}.Mask") (solder_mask_margin 0.5) (clearance 0.65))
    )
        `;
    }
};
