// Bottom-Side (B.Cu) 4-Pad Ø1.8 mm SWD Bootloader Strip (2.54 mm pitch, NO paste -> F.Cu-only PCBA!)
// Enables one-time Adafruit nRF52 UF2 bootloader flashing via 4-pin pogo/probe header (SWDIO, SWCLK, 3V3, GND).
module.exports = {
    params: {
        designator: 'J_SWD',
        SWDIO: { type: 'net', value: 'SWDIO' },
        SWCLK: { type: 'net', value: 'SWCLK' },
        VCC33: { type: 'net', value: 'VCC33' },
        GND:   { type: 'net', value: 'GND' },
    },
    body: p => {
        const r = p.r;
        return `
    (footprint "custom:SWD_TestPads_4x2mm_BCu"
        (version 20240108)
        (generator "ergogen")
        (layer "B.Cu")
        ${p.at}
        (attr board_only exclude_from_pos_files exclude_from_bom)
        (property "Reference" "${p.ref}"
            (at 0 -2.2 ${r})
            (layer "B.SilkS")
            (effects (font (size 1 1) (thickness 0.15)) (justify mirror))
        )
        (property "Value" "SWD_UF2"
            (at 0 2.2 ${r})
            (layer "B.Fab")
            (effects (font (size 0.7 0.7) (thickness 0.12)) (justify mirror))
        )
        (fp_text user "SWDIO" (at -3.81 3.75 ${r + 90}) (layer "B.SilkS") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))
        (fp_text user "SWCLK" (at -1.27 3.75 ${r + 90}) (layer "B.SilkS") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))
        (fp_text user "3V3"   (at  1.27 3.75 ${r + 90}) (layer "B.SilkS") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))
        (fp_text user "GND"   (at  3.81 3.75 ${r + 90}) (layer "B.SilkS") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))
        (fp_text user "S140 v6.1.1 ONLY (0x26000)" (at 2.2 -4.05 ${r}) (layer "B.SilkS") (effects (font (size 1 0.8) (thickness 0.15)) (justify mirror)))

        (fp_rect (start -4.95 -1.15) (end 4.95 1.15) (stroke (width 0.05) (type solid)) (fill none) (layer "B.CrtYd"))
        (pad "1" smd circle (at -3.81 0 ${r}) (size 1.8 1.8) (layers "B.Cu" "B.Mask") ${p.SWDIO.str})
        (pad "2" smd circle (at -1.27 0 ${r}) (size 1.8 1.8) (layers "B.Cu" "B.Mask") ${p.SWCLK.str})
        (pad "3" smd circle (at  1.27 0 ${r}) (size 1.8 1.8) (layers "B.Cu" "B.Mask") ${p.VCC33.str})
        (pad "4" smd circle (at  3.81 0 ${r}) (size 1.8 1.8) (layers "B.Cu" "B.Mask") ${p.GND.str})
    )
        `;
    }
};
