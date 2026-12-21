// 1.0 mm Circular SMD Test Point with Silkscreen Label (excluded from BOM/CPL)
module.exports = {
    params: {
        designator: 'TP',
        label: 'TP',
        label_x: 0,
        label_y: -1.35,
        side: 'F',
        net: { type: 'net', value: '' },
    },
    body: p => {
        const s = p.side;
        const mirror = (s === 'B') ? ' (justify mirror)' : '';
        return `
    (footprint "custom:TestPoint_Pad_D1.0mm"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr board_only exclude_from_pos_files exclude_from_bom)
        (property "Reference" "${p.ref}"
            (at 0 -1.2 ${p.r})
            (layer "${s}.Fab")
            (hide yes)
            (effects (font (size 0.6 0.6) (thickness 0.1))${mirror})
        )
        (property "Value" "${p.label}"
            (at ${p.label_x} ${p.label_y} ${p.r})
            (layer "${s}.SilkS")
            (effects (font (size 1 0.80) (thickness 0.15))${mirror})
        )
        (fp_circle (center 0 0) (end 0.7 0) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (pad "1" smd circle (at 0 0 ${p.r}) (size 1.0 1.0) (layers "${s}.Cu" "${s}.Mask") ${p.net.str})
    )
        `;
    }
};
