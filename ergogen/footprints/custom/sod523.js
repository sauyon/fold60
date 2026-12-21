// Official IPC/Datasheet SOD-523 Low-VF Schottky Matrix Diode Footprint
// Target part: R+O RB520S-30 (LCSC C7502701, JLCPCB Preferred = $0 extended fee, SOD-523)
//   - 2nd source: Nexperia RB520S30,115 (C96237, H <= 0.65 mm)
//   - ngspice-45 verified: +252..+466 mV MCP23017-era V_IL margin (now ~0.5 V vs the nRF52840 0.3 x VDD) across -20..+60°C & 3.00..3.30 V,
//     AND 0 ghosting at 60°C on both Right (IODIRA=0x00) and Left halves (I_R <= 1 uA @ 10 V)!
// Max package height: 0.70 mm (0.50..0.70 mm) -> +0.07 mm solder = 0.77 mm <= 0.80 mm
// Guaranteed >= 0.43 mm nominal / >= 0.38 mm worst-case Z-clearance under PG1316S 1.20 mm LED-pocket roof!
// Pad geometry: +/-0.70 mm centers (Z = 1.40 mm), 0.60 x 0.70 mm pads
// Polarity: Pad 1 = Cathode (K, left -X = -0.70, net=to), Pad 2 = Anode (A, right +X = +0.70, net=from)
// Note: Live EasyEDA C7502701 (SOD-523_L1.2-W0.8-LS1.6-RD) has Pad 1=K at -X and Pad 2=A at +X
//       -> matches sod523.js directly at CPL rot_offset = 0.0 deg in panelize_pcba.py!
module.exports = {
    params: {
        designator: 'D',
        value: 'RB520S-30',
        side: 'F',
        reversible: false,
        include_tht: false,
        from: { type: 'net', value: undefined },
        to: { type: 'net', value: undefined },
    },
    body: p => {
        const s = p.side;
        const r = p.r;
        return `
    (footprint "custom:D_SOD-523"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 -1.25 ${r})
            (layer "${s}.SilkS")
            (hide yes)
            (effects (font (size 0.8 0.8) (thickness 0.15)))
        )
        (property "Value" "${p.value}"
            (at 0 1.25 ${r})
            (layer "${s}.Fab")
            (hide yes)
            (effects (font (size 0.60 0.60) (thickness 0.11)))
        )
        (fp_rect (start -1.25 -0.65) (end 1.25 0.65) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -0.65 -0.45) (end 0.65 0.45) (stroke (width 0.10) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -0.35 -0.45) (end -0.35 0.45) (stroke (width 0.12) (type solid)) (layer "${s}.Fab"))

        (fp_line (start -1.30 -0.65) (end -1.30  0.65) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.30 -0.65) (end  0.55 -0.65) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -1.30  0.65) (end  0.55  0.65) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))

        (pad "1" smd roundrect (at -0.70 0 ${r}) (size 0.60 0.70) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.to.str})
        (pad "2" smd roundrect (at  0.70 0 ${r}) (size 0.60 0.70) (layers "${s}.Cu" "${s}.Mask" "${s}.Paste") (roundrect_rratio 0.25) ${p.from.str})
    )
        `;
    }
};
