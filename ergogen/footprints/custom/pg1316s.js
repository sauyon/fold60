// Kailh PG1316S (CPG1316S01D02-01, LCSC C48887637 [35 gf] / C42372112 [60 gf])
// Front-side (F.Cu) pure-SMD PCBA footprint derived from the Kailh CPG1316S01D02 datasheet:
//   - Body: 13.50 x 13.00 mm (1U square keycap: 16.00 x 16.00 mm)
//   - Signal pads 1/2: 1.55 x 2.00 mm roundrect (r = 0.39 mm) at (+/-2.50, 2.65)
//     (3.45 mm inter-pad gap matching the Kailh datasheet land pattern; EasyEDA's
//      SIM-SMD_CPG1316S01D02 land sits at x = +/-2.25 -> caliper-verify terminals)
//   - Mechanical hold-down pads ("3"): four 2.00 x 2.00 mm corner SMD pads at
//     (+/-6.35, +/-6.00), tied to GND and anchored by tented vias in route_pcbs.py
//   - Plastic locating pegs: two 1.40 mm NPTH holes at (-5.90, 2.75) [1.00 mm peg,
//     accepting both -5.842 and -5.969 EasyEDA centres with >= 0.13 mm radial margin]
//     and (5.80, -2.75) [1.20 mm peg]
//   - Inner courtyard window leaves the LED pocket clear for the SOD-523 matrix diode;
//     fiducial_notch relieves the top edge for keys straddling FID2.
module.exports = {
    params: {
        designator: 'S',
        side: 'F',
        fiducial_notch: false,
        from: { type: 'net', value: undefined },
        to: { type: 'net', value: undefined },
        gnd: { type: 'net', value: 'GND' },
    },
    body: p => {
        if (p.side !== 'F') {
            throw new Error(`custom/pg1316s is front-side only (got side="${p.side}"); pegs and silkscreen are not mirrored for B.Cu`);
        }
        const s = p.side;
        const r = p.r;
        const requireNet = (n, label) => {
            if (!n || typeof n.name !== 'string' || n.name.trim().length === 0) {
                throw new Error(`custom/pg1316s requires a non-empty "${label}" net`);
            }
            return n.str;
        };
        const optionalNet = n => (n && typeof n.name === 'string' && n.name.trim().length > 0) ? n.str : '';

        const fromNet = requireNet(p.from, 'from');
        const toNet = requireNet(p.to, 'to');
        const gndNet = optionalNet(p.gnd);

        const notchPts = p.fiducial_notch
            ? '(xy -1.5 -7.25) (xy -1.5 -5.8) (xy 1.5 -5.8) (xy 1.5 -7.25) '
            : '';
        const topSilkSegments = p.fiducial_notch ? [[-4.8, -1.6], [1.6, 4.8]] : [[-4.8, 4.8]];
        const topSilk = topSilkSegments
            .map(([x0, x1]) =>
                `(fp_line (start ${x0} -6.55) (end ${x1} -6.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))`)
            .join('\n        ');

        const cornerPads = [[-6.35, -6.0], [-6.35, 6.0], [6.35, -6.0], [6.35, 6.0]]
            .map(([x, y]) =>
                `(pad "3" smd rect (at ${x} ${y} ${r}) (size 2.0 2.0) (layers "${s}.Cu" "${s}.Paste" "${s}.Mask") (thermal_bridge_angle 45)${gndNet ? ` ${gndNet}` : ''})`)
            .join('\n        ');

        return `
    (footprint "custom:CPG1316S01D02_SMD"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 0 ${r})
            (layer "${s}.SilkS")
            (hide yes)
            (effects (font (size 1 1) (thickness 0.15)))
        )
        (property "Value" "PG1316S"
            (at 0 0 ${r})
            (layer "${s}.Fab")
            (hide yes)
            (effects (font (size 1 1) (thickness 0.15)))
        )

        (fp_poly (pts (xy -7.6 -7.25) ${notchPts}(xy 7.6 -7.25) (xy 7.6 7.25) (xy -7.6 7.25)) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -2.2 -3.9) (end 2.2 -1.15) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -8 -8) (end 8 8) (stroke (width 0.1) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_rect (start -6.75 -6.5) (end 6.75 6.5) (stroke (width 0.1) (type solid)) (fill none) (layer "${s}.Fab"))

        ${topSilk}
        (fp_line (start -4.8  6.55) (end  4.8  6.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -6.75 -1.4) (end -6.75  1.4) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start  6.75 -1.4) (end  6.75  1.4) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.3  5.55) (end  0.0  4.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start  0.0  4.55) (end  1.3  5.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.3  5.55) (end  1.3  5.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_circle (center -4.25 2.65) (end -4.05 2.65) (stroke (width 0.22) (type solid)) (fill solid) (layer "${s}.SilkS"))
        (fp_circle (center  5.8 -4.2) (end  6.15 -4.2) (stroke (width 0.30) (type solid)) (fill solid) (layer "${s}.SilkS"))

        (pad "" np_thru_hole circle (at -5.9  2.75 ${r}) (size 1.4 1.4) (drill 1.4) (layers "*.Cu" "*.Mask"))
        (pad "" np_thru_hole circle (at  5.8 -2.75 ${r}) (size 1.4 1.4) (drill 1.4) (layers "*.Cu" "*.Mask"))

        (pad "1" smd roundrect (at -2.5 2.65 ${r}) (size 1.55 2.0) (layers "${s}.Cu" "${s}.Paste" "${s}.Mask") (roundrect_rratio 0.25) (thermal_bridge_angle 45) ${fromNet})
        (pad "2" smd roundrect (at  2.5 2.65 ${r}) (size 1.55 2.0) (layers "${s}.Cu" "${s}.Paste" "${s}.Mask") (roundrect_rratio 0.25) (thermal_bridge_angle 45) ${toNet})

        ${cornerPads}
    )
        `;
    }
};
