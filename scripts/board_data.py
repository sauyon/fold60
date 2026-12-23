"""Release dimensions, approved placements and electrical pin assignments."""
import os
from dataclasses import dataclass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Shared mechanical/layout constants matching ergogen/config.yaml & cad/fold60.scad 1:1
FLOOR_T, PCB_T, CAP_H, SLAB_H = 1.1, 1.0, 4.05, 7.0
COVER_T = 1.25
PG1316_ROOF_H = 1.20      # Kailh PG1316S STEP LED-pocket plastic roof height above PCB
LIPO_CUTOUT_CX, LIPO_CUTOUT_CY, LIPO_CUTOUT_W, LIPO_CUTOUT_H = -18.0, 72.4, 21.2, 32.6
COVER_PTS_L = [
    (-3.8, 55.0), (-8.4, 55.0), (-8.4, 42.0), (-35.0, 42.0),
    (-35.0, 66.0), (-29.0, 88.0), (-29.0, 92.5), (-30.2, 96.5),
    (-45.5, 97.8), (-46.8, 99.5), (-46.8, 111.2), (-3.8, 111.2),
]
CAP, CAP_R = 16.25, 0.25
MAG_POS_L = [(-131.0, 34.0), (-106.5, 109.0), (-113.0, 21.4), (-54.0, 108.5)]
PCB_PTS_L = [(-4.5, 2.5), (-45.25, 2.5), (-69.90, 7.43), (-115.11, 20.78), (-147.75, 43.65), (-136.0, 108.2), (-132.0, 110.5), (-4.5, 110.5)]
ANT_KEEPOUT_ERG = (-25.30, 107.15, -4.50, 112.50)
E73_BELLY_KEEPOUT_ERG = (-19.60, 97.30, -12.35, 106.50)
USBC_SHELL_KEEPOUT_ERG = (-34.95, 106.05, -27.65, 112.50)
XTAL_BCU_KEEPOUT_ERG = (-21.00, 89.50, -15.40, 91.00)
XTAL_PADS_BCU_KEEPOUT_ERG = (-19.70, 91.45, -17.52, 93.45)
DX_LEFT_PANEL = 3.0
DX_RIGHT_PANEL = -3.0

# Component body envelopes for the assembly fit checks.
# Format: (cx_local_off, cy_local_off, wx, wy, max_h) in footprint-local coords, datasheet max heights.
FP_3D_DIMS = {
    "custom:CPG1316S01D02_SMD":                  (0.0,  0.0, 13.50, 13.00, 4.05),
    "custom:D_SOD-523":                          (0.0,  0.0,  1.70,  0.90, 0.77),
    "custom:D_SOD-323":                          (0.0,  0.0,  2.70,  1.40, 1.10),
    "custom:SMD_0603_1608Metric":                (0.0,  0.0,  1.80,  0.95, 1.07),
    "custom:SMD_0805_2012Metric":                (0.0,  0.0,  2.20,  1.45, 1.47),
    "custom:LED_0603_1608Metric":                (0.0,  0.0,  1.80,  0.95, 0.85),
    "custom:SOT-23":                             (0.0,  0.0,  3.05,  2.55, 1.45),
    "custom:SOT-23-5":                           (0.0,  0.0,  3.10,  3.00, 1.45),
    "custom:SOT-23-6":                           (0.0,  0.0,  3.10,  3.00, 1.45),
    "custom:Crystal_SMD_3215-2Pin":              (0.0,  0.0,  3.40,  1.70, 0.95),
    "custom:E73-2G4M08S1C":                      (0.0, -2.0, 13.00, 18.00, 3.10),
    "custom:USB_C_HRO_TYPE-C-31-M-12":           (0.0,  0.0,  8.94,  7.30, 3.21),
    "custom:JST_SH_SM02B-SRSS-TB":               (0.0,  0.0,  4.00,  4.25, 2.95),
    "custom:JUSHUO_AFC07-S14FCC-00_1x14_P0.5mm": (0.0, +1.18, 12.60, 5.20, 2.00),  # y-up local: body from tails to closed latch
    "custom:SW_Push_XKB_TS-1187A":               (0.0,  0.0,  5.10,  5.10, 1.50),
    "custom:SW_SPDT_Shouhan_MSK12C02":           (0.0,  0.0,  6.70,  2.80, 1.80),
}
# Moving parts outside the body box: (cx_local_off, cy_local_off, wx, wy, z above PCB top, h).
FP_3D_EXTRA = {
    "custom:SW_SPDT_Shouhan_MSK12C02":           (0.0, -2.125, 3.00, 1.45, 0.15, 1.25),  # slider knob
    "custom:JUSHUO_AFC07-S14FCC-00_1x14_P0.5mm": (0.0, +4.405, 12.60, 1.25, 0.0, 2.00),   # slide latch, open
}
SKIP_FP_PREFIXES = ("ceoloide:mounting_hole", "custom:Fiducial", "custom:SWD_TestPads", "custom:SolderBridge", "custom:TestPoint")


@dataclass(frozen=True)
class Part:
    name: str
    value: str
    lcsc: str
    package: str
    comment: str
    rotation: float = 0.0
    dx: float = 0.0
    dy: float = 0.0


# Independent release approval list. Local offsets are KiCad Y-down mm.
PARTS = {
    "S": Part("custom:CPG1316S01D02_SMD", "PG1316S", "C48887637",
        "CPG1316S01D02_SMD", "Kailh PG1316S CPG1316S01D02-01 35gf Scissor Switch (JLCPCB Parts Manager Pre-order)"),
    "Y1": Part("custom:Crystal_SMD_3215-2Pin", "32.768kHz", "C32346",
        "SMD-3215_2P", "Q13FC13500004 (32.768kHz 12.5pF)"),
    "D_PWR1": Part("custom:D_SOD-323", "PMEG6010CEJ", "C406049",
        "SOD-323F", "PMEG6010CEJ,115 (60V 1A/10A Low-Leakage Schottky)"),
    "D": Part("custom:D_SOD-523", "RB520S-30", "C7502701",
        "SOD-523", "RB520S-30 (SOD-523, 0.70mm max)"),
    "D_INR1": Part("custom:D_SOD-523", "RB520S-30", "C7502701",
        "SOD-523", "RB520S-30 (SOD-523, 0.70mm max)"),
    "U_MCU1": Part("custom:E73-2G4M08S1C", "E73-2G4M08S1C", "C356849",
        "WIRELM-SMD_E73-2G4M08S1C", "E73-2G4M08S1C"),
    "J_BAT1": Part("custom:JST_SH_SM02B-SRSS-TB", "SM02B-SRSS-TB", "C160402",
        "CONN-SMD_2P-P1.00_SM02B-SRSS-TB", "SM02B-SRSS-TB(LF)(SN)", dy=-0.062),
    "J_FFC_L1 J_FFC_R1": Part("custom:JUSHUO_AFC07-S14FCC-00_1x14_P0.5mm", "AFC07-S14FCC-00", "C38179",
        "FPC-SMD_14P-P0.50_AFC07-S14FCC-00", "AFC07-S14FCC-00"),
    "D_CHG1": Part("custom:LED_0603_1608Metric", "RED_0603", "C2286",
        "LED_0603", "KT-0603R Red LED"),
    "C_DIV1 C_ESD1 C_HALL1 C_INR1 C_MCU1 C_SW_G1": Part("custom:SMD_0603_1608Metric", "0.1uF", "C14663",
        "C_0603", "100nF 50V X7R 0603"),
    "R_SW_PD1 R_SW_PU1": Part("custom:SMD_0603_1608Metric", "100k", "C25803",
        "R_0603", "100k 1% 0603"),
    "R_GATE1": Part("custom:SMD_0603_1608Metric", "10k", "C25804",
        "R_0603", "10k 1% 0603"),
    "C_LDO1 C_LDO2 C_MCU2": Part("custom:SMD_0603_1608Metric", "10uF", "C19702",
        "C_0603", "10uF 10V X5R 0603"),
    "C_XL1 C_XL2": Part("custom:SMD_0603_1608Metric", "18pF", "C1647",
        "C_0603", "18pF 50V C0G 0603"),
    "R_BAT1 R_BAT2 R_CHGEN1 R_INR1": Part("custom:SMD_0603_1608Metric", "1M", "C22935",
        "R_0603", "1M 1% 0603"),
    "R_LED1": Part("custom:SMD_0603_1608Metric", "1k", "C21190",
        "R_0603", "1k 1% 0603"),
    "R_PROG1": Part("custom:SMD_0603_1608Metric", "15k", "C22809",
        "R_0603", "15k 1% 0603"),
    "C_VBM1": Part("custom:SMD_0603_1608Metric", "4.7uF", "C19666",
        "C_0603", "4.7uF 16V X5R 0603"),
    "R_CC1 R_CC2": Part("custom:SMD_0603_1608Metric", "5.1k", "C23186",
        "R_0603", "5.1k 1% 0603"),
    "F_USB1": Part("custom:SMD_0603_1608Metric", "500mA_PTC", "C2844464",
        "F_0603", "BSMD0603-050-12V (500mA 12V PTC Fuse)"),
    "R_VBUS1": Part("custom:SMD_0805_2012Metric", "2R2_1%_500mW", "C2078808",
        "R_0805", "2.2 Ohm 1% 500mW 0805"),
    "C_BAT1 C_CHG1": Part("custom:SMD_0805_2012Metric", "22uF_25V_0805", "C45783",
        "C_0805", "22uF 25V X5R 0805"),
    "Q_INR1 Q_PWR1 Q_SW1": Part("custom:SOT-23", "AO3401A", "C15127",
        "SOT-23", "AO3401A", rotation=180.0),
    "Q_CHG1": Part("custom:SOT-23", "AO3400A", "C20917",
        "SOT-23", "AO3400A", rotation=180.0),
    "U_HALL1": Part("custom:SOT-23", "DRV5032FADBZR", "C140921",
        "SOT-23-3", "DRV5032FADBZR (1.6uA Push-Pull Hall)", rotation=180.0),
    "U_LDO1": Part("custom:SOT-23", "XC6206P332MR-G", "C5446",
        "SOT-23-3", "XC6206P332MR-G (3.3V 1.0uA LDO)", rotation=180.0),
    "U_CHG1": Part("custom:SOT-23-5", "MCP73831T-2ACI/OT", "C424093",
        "SOT-23-5", "MCP73831T-2ACI/OT", rotation=270.0),
    "U_ESD1": Part("custom:SOT-23-6", "USBLC6-2SC6", "C7519",
        "SOT-23-6", "USBLC6-2SC6", rotation=270.0),
    "SW_AUX1 SW_AUX2 SW_AUX3 SW_AUX4 SW_RST1": Part("custom:SW_Push_XKB_TS-1187A", "TS-1187A-B-A-B", "C318884",
        "SW-SMD_4P-L5.1-W5.1", "TS-1187A-B-A-B"),
    "SW_PWR1": Part("custom:SW_SPDT_Shouhan_MSK12C02", "MSK12C02", "C431540",
        "SW-SMD_MSK12C02", "MSK12C02", dy=-0.55),
    "J_USB1": Part("custom:USB_C_HRO_TYPE-C-31-M-12", "TYPE-C-31-M-12", "C165948",
        "USB-C-SMD_TYPE-C-31-M-12", "TYPE-C-31-M-12", dy=-1.497),
}


RIGHT_REFS = {"J_FFC_R1"}
RIGHT_REFS.update(f"SW_AUX{i}" for i in range(1, 5))


def approved_population(name):
    """The panel renumbers the right S1–31 and D1–31 to S32–62 and D32–62."""
    count = 62 if name == "panel" else 31
    refs = {f"{prefix}{i}": PARTS[prefix] for prefix in ("S", "D") for i in range(1, count + 1)}
    if name != "left":
        refs.update({f"D_AUX{i}": PARTS["D"] for i in range(1, 5)})
    for group, part in PARTS.items():
        if group in ("S", "D"):
            continue
        for ref in group.split():
            side = "right" if ref in RIGHT_REFS else "left"
            if name in (side, "panel"):
                refs[ref] = part
    return refs


def numbered(*nets):
    return [(str(i), net) for i, net in enumerate(nets, start=1)]


PINOUTS = {
    "J_BAT1": numbered("GND", "BAT_P") + [("MP", "")] * 2,
    "U_ESD1": numbered("USB_DN", "GND", "USB_DP", "USB_DP", "VBUS_RAW", "USB_DN"),
    "J_SWD1": numbered("SWDIO", "SWCLK", "VCC33", "GND"),
    "Q_PWR1": numbered("VBUS", "VSYS", "BAT_SW"),
    "U_LDO1": numbered("GND", "VCC33", "VSYS"),
    "U_CHG1": numbered("CHG_STAT", "GND", "BAT_P", "VBUS", "CHG_PROG"),
    "U_HALL1": numbered("VCC33", "HALL_FOLD", "GND"),
    "Y1": numbered("XL1", "XL2"),
    "D_PWR1": numbered("VSYS", "VBUS"),
    "D_CHG1": numbered("CHG_STAT", "CHG_LED_A"),
    "C_CHG1": numbered("VBUS", "GND"),
    "C_BAT1": numbered("BAT_P", "GND"),
    "C_ESD1": numbered("GND", "VBUS_RAW"),
    "R_PROG1": numbered("CHG_PROG", "CHG_PROG_LO"),
    "Q_CHG1": numbered("CHG_EN", "GND", "CHG_PROG_LO"),
    "R_CHGEN1": numbered("CHG_EN", "VCC33"),
    "D_INR1": numbered("INR_GATE", "GND"),
    "F_USB1": numbered("VBUS_RAW", "VBUS_FUSED"),
    "R_VBUS1": numbered("VBUS_RAW", "VBUS_NRF"),
    "C_VBM1": numbered("GND", "VBUS_NRF"),
    "Q_INR1": numbered("INR_GATE", "VBUS_FUSED", "VBUS"),
    "R_INR1": numbered("GND", "INR_GATE"),
    "C_INR1": numbered("INR_GATE", "VBUS_FUSED"),
    "Q_SW1": numbered("SW_GATE", "BAT_P", "BAT_SW_IN"),
    "R_SW_PU1": numbered("SW_PWR_OFF", "BAT_P"),
    "R_SW_PD1": numbered("SW_PWR_ON", "GND"),
    "C_SW_G1": numbered("SW_GATE", "BAT_P"),
    "SW_PWR1": numbered("SW_PWR_OFF", "SW_GATE", "SW_PWR_ON") + [("SH", "GND")] * 4,
    "J_USB1": [
        ("A1B12", "GND"), ("A4B9", "VBUS_RAW"), ("A5", "USB_CC1"),
        ("A6", "USB_DP"), ("A7", "USB_DN"), ("A8", ""),
        ("B1A12", "GND"), ("B4A9", "VBUS_RAW"), ("B5", "USB_CC2"),
        ("B6", "USB_DP"), ("B7", "USB_DN"), ("B8", ""),
    ] + [("SH", "GND")] * 4,
}
