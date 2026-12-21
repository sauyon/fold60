// JUSHUO AFC07-S14FCC-00 (LCSC C38179) — 14-Position 0.5 mm Pitch Bottom-Contact Slide-Lock FFC ZIF
// Land pattern = EasyEDA C38179 footprint (FPC-SMD_14P-P0.50_AFC07-S14FCC-00) 1:1, so CPL needs no offset:
//   - Signal pads 1..14: x = -3.25..+3.25 (0.5 mm pitch), y = +1.17, 0.25 x 1.25 mm
//   - Fitting-nail pads: (x = +/-4.67, y = -1.17), 2.00 x 3.00 mm
// Datasheet (AFC07 series, 14 ckts): body 12.6 mm wide (DIM D), 5.20 mm deep latch closed / 6.45 mm open, 2.00 mm tall.
//   - EasyEDA 3D model: closed latch face (FFC mouth) at y = -3.78, solder tails reach y = +1.42.
//   - FFC enters from -Y in KiCad. In Ergogen (Y up), rotate = -90 opens the mouth toward +X; rotate = 90 toward -X.
module.exports = {
    params: {
        designator: 'J_FFC',
        side: 'F',
        reversible: false,
        P1: { type: 'net', value: 'GND' },
        P2: { type: 'net', value: '' },
        P3: { type: 'net', value: '' },
        P4: { type: 'net', value: '' },
        P5: { type: 'net', value: '' },
        P6: { type: 'net', value: '' },
        P7: { type: 'net', value: '' },
        P8: { type: 'net', value: '' },
        P9: { type: 'net', value: '' },
        P10: { type: 'net', value: '' },
        P11: { type: 'net', value: '' },
        P12: { type: 'net', value: '' },
        P13: { type: 'net', value: '' },
        P14: { type: 'net', value: 'GND' },
    },
    body: p => {
        const nets = [p.P1, p.P2, p.P3, p.P4, p.P5, p.P6, p.P7, p.P8, p.P9, p.P10, p.P11, p.P12, p.P13, p.P14];
        const s = p.side;

        let pads = '';
        for (let i = 0; i < 14; i++) {
            const x = -3.25 + 0.5 * i;
            pads += `
        (pad "${i + 1}" smd rect (at ${x.toFixed(2)} 1.17 ${p.r}) (size 0.25 1.25) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") ${nets[i].str})`;
        }
        pads += `
        (pad "MP" smd rect (at -4.67 -1.17 ${p.r}) (size 2.0 3.0) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste"))
        (pad "MP" smd rect (at  4.67 -1.17 ${p.r}) (size 2.0 3.0) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste"))`;

        return `
    (footprint "custom:JUSHUO_AFC07-S14FCC-00_1x14_P0.5mm"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 -2.4 ${p.r})
            (layer "${s}.SilkS")
            (effects (font (size 1 0.9) (thickness 0.15)))
        )
        (property "Value" "AFC07-S14FCC-00"
            (at 0 -6.2 ${p.r})
            (layer "${s}.Fab")
            (effects (font (size 0.8 0.8) (thickness 0.12)))
        )
        (fp_rect (start -6.55 -5.30) (end 6.55 2.10) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_line (start -6.30 1.42) (end 6.30 1.42) (stroke (width 0.1) (type solid)) (layer "${s}.Fab"))
        (fp_line (start -6.30 -3.78) (end 6.30 -3.78) (stroke (width 0.1) (type solid)) (layer "${s}.Fab"))
        (fp_line (start -6.30 -5.03) (end 6.30 -5.03) (stroke (width 0.1) (type solid)) (layer "${s}.Fab"))
        (fp_line (start -6.30 -3.78) (end -6.30 0.40) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start 6.30 -3.78) (end 6.30 0.40) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -6.30 -3.78) (end 6.30 -3.78) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_poly (pts (xy -3.25 2.15) (xy -3.55 2.55) (xy -2.95 2.55)) (stroke (width 0.15) (type solid)) (fill solid) (layer "${s}.SilkS"))
        (fp_text user "CONTACTS DOWN" (at 0 3.7 ${p.r}) (layer "${s}.SilkS") (effects (font (size 1 0.8) (thickness 0.15))))
        ${pads}
    )
        `;
    }
};
