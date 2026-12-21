// Ebyte E73-2G4M08S1C (LCSC C356849) — Nordic nRF52840 BLE 5.0 SMD Module (13.0 x 18.0 x 3.0 mm, 3.00 +/- 0.1 mm)
// Exact 43-pad pure-SMD land pattern aligned 1:1 with EasyEDA/JLCPCB C356849 origin & 0-deg orientation:
//   - Body outline: x = [-6.50, +6.50] (13.0 mm), y = [-7.00, +11.00] (18.0 mm)
//   - Ceramic chip antenna zone: y = [+7.00 .. +11.00] in KiCad local (+Y)
//     -> When placed at rotate = 180 in Ergogen/KiCad, antenna points toward Ergogen +Y (rear perimeter y=106.5)!
//   - All 43 pads pure SMD (F.Cu + F.Paste + F.Mask, ZERO open via-in-pad PTHs for clean JLCPCB reflow!)
//   - Pinout cross-verified 43/43 against both EasyEDA C356849 official symbol & joric/nrfmicro schematic!
module.exports = {
    params: {
        designator: 'U_MCU',
        side: 'F',
        P1:  { type: 'net', value: '' }, // P1.11
        P2:  { type: 'net', value: '' }, // P1.10
        P3:  { type: 'net', value: '' }, // P0.03 / AIN1
        P4:  { type: 'net', value: '' }, // P0.28 / AIN4
        P5:  { type: 'net', value: 'GND' },
        P6:  { type: 'net', value: '' }, // P1.13
        P7:  { type: 'net', value: '' }, // P0.02 / AIN0
        P8:  { type: 'net', value: '' }, // P0.29 / AIN5
        P9:  { type: 'net', value: '' }, // P0.31 / AIN7
        P10: { type: 'net', value: '' }, // P0.30 / AIN6
        P11: { type: 'net', value: '' }, // P0.00 / XL1
        P12: { type: 'net', value: '' }, // P0.26
        P13: { type: 'net', value: '' }, // P0.01 / XL2
        P14: { type: 'net', value: '' }, // P0.06
        P15: { type: 'net', value: '' }, // P0.05 / AIN3
        P16: { type: 'net', value: '' }, // P0.08
        P17: { type: 'net', value: '' }, // P1.09
        P18: { type: 'net', value: '' }, // P0.04 / AIN2
        P19: { type: 'net', value: 'VCC33' }, // VDD
        P20: { type: 'net', value: '' }, // P0.12
        P21: { type: 'net', value: 'GND' },
        P22: { type: 'net', value: '' }, // P0.07
        P23: { type: 'net', value: 'VCC33' }, // VDDH (shorted to VDD in normal 3.3V mode!)
        P24: { type: 'net', value: 'GND' },
        P25: { type: 'net', value: '' }, // DCCH (NC in normal voltage mode)
        P26: { type: 'net', value: '' }, // P0.18 / nRESET
        P27: { type: 'net', value: 'VBUS' }, // VBUS (5V USB sense/reg input)
        P28: { type: 'net', value: '' }, // P0.15
        P29: { type: 'net', value: 'USB_DN' }, // USB D-
        P30: { type: 'net', value: '' }, // P0.17
        P31: { type: 'net', value: 'USB_DP' }, // USB D+
        P32: { type: 'net', value: '' }, // P0.20
        P33: { type: 'net', value: '' }, // P0.13
        P34: { type: 'net', value: '' }, // P0.22
        P35: { type: 'net', value: '' }, // P0.24
        P36: { type: 'net', value: '' }, // P1.00
        P37: { type: 'net', value: 'SWDIO' },
        P38: { type: 'net', value: '' }, // P1.02
        P39: { type: 'net', value: 'SWCLK' },
        P40: { type: 'net', value: '' }, // P1.04
        P41: { type: 'net', value: '' }, // P0.09 / NFC1
        P42: { type: 'net', value: '' }, // P1.06
        P43: { type: 'net', value: '' }, // P0.10 / NFC2
    },
    body: p => {
        const s = p.side;
        const netStr = n => (n && n.name && n.name.length > 0) ? n.str : '';
        const rot = p.r;

        // Exact EasyEDA C356849 coordinates (1.27 mm pitch; slightly trimmed width 0.80 mm for crisp solder mask dams)
        // Format: [num, x, y, w, h, net]
        // Note: KiCad pad size (w, h) is given BEFORE pad rotation `rot` (aligned with footprint axes).
        const padDefs = [
            // Right outer edge (x = +6.505, horizontal pads 1.80 x 0.80)
            [ 1,  6.505,  7.015, 1.80, 0.80, p.P1 ],
            [ 2,  6.505,  5.745, 1.80, 0.80, p.P2 ],
            [ 3,  6.505,  4.475, 1.80, 0.80, p.P3 ],
            [ 4,  6.505,  3.205, 1.80, 0.80, p.P4 ],
            [ 5,  6.505,  1.935, 1.80, 0.80, p.P5 ],
            [ 6,  6.505,  0.665, 1.80, 0.80, p.P6 ],
            [ 7,  6.505, -0.605, 1.80, 0.80, p.P7 ],
            [ 8,  6.505, -1.875, 1.80, 0.80, p.P8 ],
            [ 9,  6.505, -3.145, 1.80, 0.80, p.P9 ],
            [10,  6.505, -4.415, 1.80, 0.80, p.P10],

            // Top edge outer (y = -7.015, vertical pads 0.80 x 1.80) & staggered inner (y = -4.915, 0.85 x 0.85)
            [11,  4.445, -7.015, 0.80, 1.80, p.P11],
            [12,  3.810, -4.915, 0.85, 0.85, p.P12],
            [13,  3.175, -7.015, 0.80, 1.80, p.P13],
            [14,  2.540, -4.915, 0.85, 0.85, p.P14],
            [15,  1.905, -7.015, 0.80, 1.80, p.P15],
            [16,  1.270, -4.915, 0.85, 0.85, p.P16],
            [17,  0.635, -7.015, 0.80, 1.80, p.P17],
            [18,  0.000, -4.915, 0.85, 0.85, p.P18],
            [19, -0.635, -7.015, 0.80, 1.80, p.P19],
            [20, -1.270, -4.915, 0.85, 0.85, p.P20],
            [21, -1.905, -7.015, 0.80, 1.80, p.P21],
            [22, -2.540, -4.915, 0.85, 0.85, p.P22],
            [23, -3.175, -7.015, 0.80, 1.80, p.P23],
            [24, -3.810, -4.915, 0.85, 0.85, p.P24],
            [25, -4.445, -7.015, 0.80, 1.80, p.P25],

            // Left edge outer (x = -6.505, horizontal pads 1.80 x 0.80) & staggered inner (x = -4.405, 0.85 x 0.85)
            [26, -6.505, -4.415, 1.80, 0.80, p.P26],
            [27, -6.505, -3.145, 1.80, 0.80, p.P27],
            [28, -4.405, -2.510, 0.85, 0.85, p.P28],
            [29, -6.505, -1.875, 1.80, 0.80, p.P29],
            [30, -4.405, -1.240, 0.85, 0.85, p.P30],
            [31, -6.505, -0.605, 1.80, 0.80, p.P31],
            [32, -4.405,  0.030, 0.85, 0.85, p.P32],
            [33, -6.505,  0.665, 1.80, 0.80, p.P33],
            [34, -4.405,  1.300, 0.85, 0.85, p.P34],
            [35, -6.505,  1.935, 1.80, 0.80, p.P35],
            [36, -4.405,  2.570, 0.85, 0.85, p.P36],
            [37, -6.505,  3.205, 1.80, 0.80, p.P37],
            [38, -4.405,  3.840, 0.85, 0.85, p.P38],
            [39, -6.505,  4.475, 1.80, 0.80, p.P39],
            [40, -4.405,  5.110, 0.85, 0.85, p.P40],
            [41, -6.505,  5.745, 1.80, 0.80, p.P41],
            [42, -4.405,  6.380, 0.85, 0.85, p.P42],
            [43, -6.505,  7.015, 1.80, 0.80, p.P43],
        ];

        let pads = '';
        for (const [num, x, y, w, h, net] of padDefs) {
            pads += `
        (pad "${num}" smd rect (at ${x.toFixed(3)} ${y.toFixed(3)} ${rot}) (size ${w.toFixed(2)} ${h.toFixed(2)}) (layers "${s}.Cu" "${s}.Paste" "${s}.Mask") ${netStr(net)})`;
        }

        return `
    (footprint "custom:E73-2G4M08S1C"
        (version 20240108)
        (generator "ergogen")
        (layer "${s}.Cu")
        ${p.at}
        (attr smd)
        (property "Reference" "${p.ref}"
            (at 0 0 ${rot})
            (layer "${s}.SilkS")
            (effects (font (size 1 1) (thickness 0.15)))
        )
        (property "Value" "E73-2G4M08S1C"
            (at 0 2.0 ${rot})
            (layer "${s}.Fab")
            (effects (font (size 0.9 0.9) (thickness 0.14)))
        )
        (fp_rect (start -7.65 -8.15) (end 7.65 11.20) (stroke (width 0.05) (type solid)) (fill none) (layer "${s}.CrtYd"))
        (fp_rect (start -6.50 -7.00) (end 6.50 11.00) (stroke (width 0.12) (type solid)) (fill none) (layer "${s}.Fab"))
        (fp_line (start -6.50 7.00) (end 6.50 7.00) (stroke (width 0.12) (type dash)) (layer "${s}.Fab"))
        (fp_line (start -6.50 7.80) (end -6.50 10.50) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start -6.50 10.50) (end 6.50 10.50) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_line (start 6.50 10.50) (end 6.50 7.80) (stroke (width 0.15) (type solid)) (layer "${s}.SilkS"))
        (fp_text user "ANTENNA KEEPOUT" (at 0 9.0 ${rot}) (layer "${s}.SilkS") (effects (font (size 1 0.8) (thickness 0.15))))
        (fp_circle (center 7.85 7.015) (end 8.15 7.015) (stroke (width 0.35) (type solid)) (fill solid) (layer "${s}.SilkS"))
        ${pads}
    )
        `;
    }
};
