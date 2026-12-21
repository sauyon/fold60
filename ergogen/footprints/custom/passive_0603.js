// Official KiCad IPC 0603 (1608 Metric) SMD Resistor / Capacitor / LED Footprint (JLCPCB Basic Parts)
// For LEDs (is_led: true): Pin 1 = Cathode (K, left -X = -0.825), Pin 2 = Anode (A, right +X = +0.825).
// Matches live EasyEDA C2286 (LED-SMD_L1.6-W0.8-R-RD: Pad 2=K @ -0.750 mm, Pad 1=A @ +0.750 mm) at 0.0 deg CPL rotation!
module.exports = {
    params: {
        designator: 'R',
        hide_reference: false,
        value: '10k',
        side: 'F',
        is_led: false,
        P1: { type: 'net', value: '' },
        P2: { type: 'net', value: '' },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        const fpName = p.is_led ? 'custom:LED_0603_1608Metric' : 'custom:SMD_0603_1608Metric';
        const cathodeMark = p.is_led ? `
        (fp_line (start -1.45 -0.55) (end -1.45 0.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))` : '';
        return `
    (footprint "${fpName}"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 -1.35 ${r})
            ${p.hide_reference ? '(hide yes)' : ''}
            (layer "${s}.SilkS")
            (effects (font (size 1 0.68) (thickness 0.15)))
        )
        (property "Value" "${p.value}"
            (at 0 1.30 ${r})
            (layer "${s}.Fab")
            (effects (font (size 0.6 0.6) (thickness 0.11)))
        )
        (fp_rect (start -1.48 -0.73) (end 1.48 0.73) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -0.80 -0.40) (end 0.80 0.40) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -0.25 -0.55) (end 0.25 -0.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -0.25  0.55) (end 0.25  0.55) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))${cathodeMark}
        (pad "1" smd roundrect (at -0.825 0 ${r}) (size 0.80 0.95) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.P1.str})
        (pad "2" smd roundrect (at  0.825 0 ${r}) (size 0.80 0.95) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.P2.str})
    )
        `;
    }
};
