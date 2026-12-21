"""Source checks for the Fold60 ZMK board and shield."""
import os
import re
from checks import ok, fail
from board_data import ROOT


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def verify_zmk():
    print("\n=== (b) Source checks for ZMK Zephyr 4.1 HWMv2 Board, 67-Input Composite KScan, Hall Soft-Off Wake & Keymap ===")
    mod_yml_path = os.path.join(ROOT, "zephyr/module.yml")
    if not os.path.exists(mod_yml_path):
        fail("Missing zephyr/module.yml (required for board_root: zmk)")
    mod_yml = _read(mod_yml_path)
    if "board_root: zmk" not in mod_yml:
        fail("zephyr/module.yml missing 'board_root: zmk'")

    board_dir = os.path.join(ROOT, "zmk/boards/fold60/fold60_e73")
    for fn in [
        "board.yml", "Kconfig.fold60_e73", "Kconfig.defconfig",
        "fold60_e73_defconfig", "fold60_e73.dts",
        "fold60_e73_nrf52840_zmk.dts", "fold60_e73_nrf52840_zmk_defconfig",
    ]:
        if not os.path.exists(os.path.join(board_dir, fn)):
            fail(f"Missing ZMK E73 board file: {fn}")

    board_yml = _read(os.path.join(board_dir, "board.yml"))
    if "variants:" not in board_yml or "name: zmk" not in board_yml:
        fail("board.yml missing HWMv2 'variants: [{name: zmk}]'")

    kconfig_board = _read(os.path.join(board_dir, "Kconfig.fold60_e73"))
    for req in ["bool", "select ZMK_BOARD_COMPAT", "imply RETAINED_MEM", "imply RETENTION", "imply RETENTION_BOOT_MODE"]:
        if req not in kconfig_board:
            fail(f"Kconfig.fold60_e73 missing {req!r}")

    kconfig_def = _read(os.path.join(board_dir, "Kconfig.defconfig"))
    if re.search(r"^\s*config\s+BOARD\b", kconfig_def, re.M):
        fail("Kconfig.defconfig still has legacy HWMv1 'config BOARD'")
    if "SOC_DCDC_NRF52X" in kconfig_def:
        fail("Kconfig.defconfig still references deprecated SOC_DCDC_NRF52X")
    if re.search(r"^\s*config\s+BT_CTLR\b", kconfig_def, re.M):
        fail("Kconfig.defconfig still references deprecated BT_CTLR")

    for dfn in ["fold60_e73_defconfig", "fold60_e73_nrf52840_zmk_defconfig"]:
        df = _read(os.path.join(board_dir, dfn))
        for bad in ["CONFIG_ARM=", "CONFIG_SOC_SERIES_NRF52X=", "CONFIG_SOC_NRF52840_QIAA=", "CONFIG_BOARD_FOLD60_E73=", "CONFIG_SOC_DCDC_NRF52X=", "CONFIG_CLOCK_CONTROL_NRF_K32SRC_20PPM=y"]:
            if bad in df:
                fail(f"{dfn} still contains promptless/deprecated/stale HWMv2 symbol {bad}")
        if "CONFIG_CLOCK_CONTROL_NRF_K32SRC_50PPM=y" not in df:
            fail(f"{dfn} missing CONFIG_CLOCK_CONTROL_NRF_K32SRC_50PPM=y (#11)")

    board_dts = _read(os.path.join(board_dir, "fold60_e73.dts"))
    for req in [
        "nrf52840_qiaa", "nrf52840_uf2_boot_mode.dtsi", "voltage-divider",
        "output-ohms = <1000000>", "full-ohms = <2000000>", "chg-en-gpios", "code_partition", "0x26000",
    ]:
        if req not in board_dts:
            fail(f"fold60_e73.dts missing {req}")
    if "7.3.0" in board_dts:
        fail("fold60_e73.dts still references S140 7.3.0 (contradicts 0x26000 S140 6.1.1 map!)")
    if "NRF5X_REG_MODE_DCDC" in board_dts:
        fail("fold60_e73.dts still forces REG1 DC/DC mode without primary E73 internal inductor schematic (H7!)")

    build_yaml = _read(os.path.join(ROOT, "zmk/build.yaml"))
    for req_by in ["fold60_e73//zmk", "settings_reset", "snippet: fold60-k32src-rc"]:
        if req_by not in build_yaml:
            fail(f"zmk/build.yaml missing required build target/entry: {req_by!r}")
    for bad_by in ["EXTRA_CONF_FILE=zmk/bringup/", "EXTRA_DTC_OVERLAY_FILE=zmk/bringup/"]:
        if bad_by in build_yaml:
            fail(f"zmk/build.yaml uses fragile relative CMake path {bad_by!r} instead of a Zephyr snippet!")

    shield_yml = _read(os.path.join(ROOT, "zmk/boards/shields/fold60/fold60.zmk.yml"))
    if "seeeduino_xiao_ble" in shield_yml or "fold60_e73" not in shield_yml:
        fail("fold60.zmk.yml requires not updated to fold60_e73")

    shield_dir = os.path.join(ROOT, "zmk/boards/shields/fold60")
    overlay = _read(os.path.join(shield_dir, "fold60.overlay"))
    dtsi = _read(os.path.join(shield_dir, "fold60.dtsi"))
    keymap = _read(os.path.join(shield_dir, "fold60.keymap"))
    conf = _read(os.path.join(shield_dir, "fold60.conf"))
    module_yml = _read(os.path.join(ROOT, "zephyr/module.yml"))
    for req in ["board_root: zmk", "dts_root: zmk", "snippet_root: ."]:
        if req not in module_yml:
            fail(f"zephyr/module.yml missing {req!r}")
    for snip_rel, req_lines in [
        ("snippets/fold60-k32src-rc/snippet.yml", ["name: fold60-k32src-rc", "EXTRA_CONF_FILE: ../../zmk/bringup/k32src_rc.conf"]),
    ]:
        snip_path = os.path.join(ROOT, snip_rel)
        if not os.path.exists(snip_path):
            fail(f"Missing Zephyr bring-up snippet manifest: {snip_rel}")
        snip_txt = _read(snip_path)
        for req_s in req_lines:
            if req_s not in snip_txt:
                fail(f"{snip_rel} missing {req_s!r}")
    for rel in [
        "zmk/dts/bindings/misc/fold60,hall-soft-off-waker.yaml",
        "zmk/dts/bindings/vendor-prefixes.txt",
    ]:
        if not os.path.exists(os.path.join(ROOT, rel)):
            fail(f"Missing ZMK devicetree binding file: {rel}")
    for fn in ["CMakeLists.txt", "Kconfig.shield", "usb_suspend_charge.c", "hall_soft_off_waker.c"]:
        if not os.path.exists(os.path.join(shield_dir, fn)):
            fail(f"Missing ZMK shield driver file: {fn}")
    for old_fn in ["mcp23017_boot.c", "kscan_right_guard.c", "mcp23017_soft_off.c", "hall_wakeup_trigger.c",
                   "kscan_mcp23017.c", "fold60_gpiote_guard.c", "fold60_gpiote_guard.h"]:
        if os.path.exists(os.path.join(shield_dir, old_fn)):
            fail(f"Superseded ZMK shield file still present: {old_fn}")
    if os.path.exists(os.path.join(ROOT, "zmk/dts/bindings/misc/fold60,hall-wakeup-trigger.yaml")):
        fail("Superseded fold60,hall-wakeup-trigger binding still present (replaced by fold60,hall-soft-off-waker)")
    kconfig_shield = _read(os.path.join(shield_dir, "Kconfig.shield"))
    if "select REBOOT" not in kconfig_shield:
        fail("zmk/boards/shields/fold60/Kconfig.shield missing 'select REBOOT' (hall_soft_off_waker.c reboots if the lid is open)")
    cmake_txt = re.sub(r"#\[\[.*?\]\]", "", _read(os.path.join(shield_dir, "CMakeLists.txt")), flags=re.S)
    cmake_txt = re.sub(r"#[^\n]*", "", cmake_txt)
    for req_cm in ["usb_suspend_charge.c", "hall_soft_off_waker.c"]:
        if req_cm not in cmake_txt:
            fail(f"zmk/boards/shields/fold60/CMakeLists.txt missing {req_cm!r}")
    charge_src = re.sub(r"/\*.*?\*/|//[^\n]*", "", _read(os.path.join(shield_dir, "usb_suspend_charge.c")), flags=re.S)
    for req_cs in [
        "chg_en_gpios", "zmk_usb_is_hid_ready()", "ZMK_SUBSCRIPTION(usb_suspend_charge, zmk_usb_conn_state_changed)",
        "PM_DEVICE_ACTION_SUSPEND", "GPIO_DISCONNECTED", "PM_DEVICE_DEFINE",
    ]:
        if req_cs not in charge_src:
            fail(f"usb_suspend_charge.c missing {req_cs!r} (suspend gating or soft-off release)")
    if (
        not re.search(
            r"\b(?:zmk_usb_get_status\s*\(\s*\)\s*==\s*USB_DC_SUSPEND|USB_DC_SUSPEND\s*==\s*zmk_usb_get_status\s*\(\s*\))\b",
            charge_src,
        )
        or re.search(
            r"(?:!=\s*USB_DC_SUSPEND|USB_DC_SUSPEND\s*!=|!\s*\(\s*(?:zmk_usb_get_status\s*\(\s*\)\s*==\s*USB_DC_SUSPEND|USB_DC_SUSPEND\s*==\s*zmk_usb_get_status\s*\(\s*\)))",
            charge_src,
        )
    ):
        fail("usb_suspend_charge.c must check zmk_usb_get_status() == USB_DC_SUSPEND (not != or negated)")
    hall_waker_src = _read(os.path.join(shield_dir, "hall_soft_off_waker.c"))
    for req_hw in [
        "fold60_hall_soft_off_waker", "pm_device_init_suspended", "irq_disable(DT_IRQN(DT_NODELABEL(gpiote)))",
        "GPIO_INT_LEVEL_ACTIVE", "gpio_pin_get_dt", "sys_reboot(SYS_REBOOT_COLD)",
    ]:
        if req_hw not in hall_waker_src:
            fail(f"hall_soft_off_waker.c missing GPIOTE-masked arm / open-lid reboot logic: {req_hw!r}")
    if "fold60_gpiote_guard" in hall_waker_src:
        fail("hall_soft_off_waker.c must not depend on fold60_gpiote_guard (removed with the MCP23017)")
    for rel in [
        "zmk/bringup/k32src_rc.conf",
    ]:
        if not os.path.exists(os.path.join(ROOT, rel)):
            fail(f"Missing first-article bring-up fallback config: {rel}")

    # B5 check: kscan0 composite MUST have wakeup-source; directly inside its node and include the 10x7 matrix
    m_k0 = re.search(r"(?m)^([ \t]*)kscan0\s*:\s*kscan_composite\s*\{(.*?)\n\1\};", overlay, re.S)
    if not m_k0 or "wakeup-source;" not in m_k0.group(2) or "<&kscan_matrix>" not in m_k0.group(2):
        fail("fold60.overlay kscan0 (zmk,kscan-composite) missing 'wakeup-source;' or '<&kscan_matrix>'!")

    # Hall-only soft-off wake check (no &kscan_matrix in soft_off_wakers so folded bag squeezes do not wake/reboot!)
    m_sow = re.search(r"soft_off_wakers\s*\{(.*?)\n\s*\};", overlay, re.S)
    if not m_sow or "&hall_wakeup_trigger" not in m_sow.group(1) or "&kscan_matrix" in m_sow.group(1):
        fail("fold60.overlay soft_off_wakers must use Hall-only wake (&hall_wakeup_trigger without &kscan_matrix)!")

    # Per-node debounce: kscan_matrix 1/5 ms; kscan_hall 600/5 ms @ 20 ms scan (ignores brief magnet passes;
    # wakeup-source for idle-sleep fold wake)
    for node_pat, node_label, req_props in [
        (r"kscan_matrix\s*:\s*kscan_matrix\s*\{(.*?)\n\s*\};", "kscan_matrix",
         ["debounce-press-ms = <1>;", "debounce-release-ms = <5>;", "wakeup-source;"]),
        (r"kscan_hall\s*:\s*kscan_hall\s*\{(.*?)\n\s*\};", "kscan_hall",
         ["wakeup-source;", "input-gpios = <&gpio0 24 GPIO_ACTIVE_LOW>;",
          "debounce-scan-period-ms = <20>;", "debounce-press-ms = <600>;", "debounce-release-ms = <5>;"]),
        (r"hall_wakeup_trigger\s*:\s*hall_wakeup_trigger\s*\{(.*?)\n\s*\};", "hall_wakeup_trigger",
         ['"fold60,hall-soft-off-waker"', "gpios = <&gpio0 24 GPIO_ACTIVE_HIGH>;", "wakeup-source;"]),
    ]:
        m_node = re.search(node_pat, overlay, re.S)
        if not m_node:
            fail(f"fold60.overlay missing {node_label} node!")
        for prop in req_props:
            if prop not in m_node.group(1):
                fail(f"fold60.overlay {node_label} missing {prop!r}")

    for req in [
        '"zmk,kscan-composite"', '"zmk,kscan-gpio-matrix"', '"zmk,kscan-gpio-direct"',
        "GPIO_PULL_UP",
        'diode-direction = "row2col"', '"fold60,hall-soft-off-waker"', '"zmk,soft-off-wakeup-sources"',
    ]:
        if req not in overlay:
            fail(f"fold60.overlay missing {req}")
    for forbidden in ['"microchip,mcp23017"', '"fold60,mcp23017-kscan"', "&i2c0", "kscan_right", "kscan_left",
                      '"fold60,hall-wakeup-trigger"', '"zmk,gpio-key-wakeup-trigger"']:
        if forbidden in overlay:
            fail(f"fold60.overlay still contains superseded entry {forbidden!r}")
    if re.search(r"^\s*&soft_off\b", overlay, re.M):
        fail("fold60.overlay MUST NOT reference &soft_off before behaviors.dtsi is included!")
    if "CONFIG_NFCT_PINS_AS_GPIOS=y" in conf:
        fail("fold60.conf should NOT need CONFIG_NFCT_PINS_AS_GPIOS=y on E73!")
    for forbidden_cfg in ["CONFIG_I2C=y", "CONFIG_GPIO_MCP230XX=y", "CONFIG_GPIO_HOGS=y", "CONFIG_GPIO_HOGS_INIT_PRIORITY", "CONFIG_BT_CTLR_TX_PWR_PLUS_8=y"]:
        if forbidden_cfg in conf:
            fail(f"fold60.conf still contains superseded/unsafe config {forbidden_cfg!r}")
    for req in [
        "CONFIG_BT_CTLR_TX_PWR_0=y",
        "CONFIG_ZMK_SLEEP=y",
        "CONFIG_ZMK_PM_SOFT_OFF=y", "CONFIG_PM_DEVICE=y",
        "CONFIG_PM_DEVICE_RUNTIME=y", "CONFIG_PM_DEVICE_SYSTEM_MANAGED=y",
        "CONFIG_USB_SELF_POWERED=n", "CONFIG_USB_MAX_POWER=125",
        "CONFIG_ZMK_BATTERY_REPORTING=y",
        "CONFIG_ZMK_KSCAN_DEBOUNCE_PRESS_MS=-1", "CONFIG_ZMK_KSCAN_DEBOUNCE_RELEASE_MS=-1",
        "CONFIG_ZMK_BLE_EXPERIMENTAL_CONN=y", "CONFIG_ZMK_USB_BOOT=y",
    ]:
        if req not in conf:
            fail(f"fold60.conf missing {req}")
    m_q = re.search(r"^\s*CONFIG_ZMK_KSCAN_EVENT_QUEUE_SIZE=(\d+)\s*$", conf, re.M)
    if not m_q or int(m_q.group(1)) < 67:
        fail(f"fold60.conf CONFIG_ZMK_KSCAN_EVENT_QUEUE_SIZE must be >= 67 (got {m_q.group(1) if m_q else 'missing'})")
    ok(f"ZMK structural config/DT/source checks passed: fold60_e73//zmk (safe LDO REG1, 50 ppm LFXO, 250 mA bus-powered USB), CONFIG_ZMK_KSCAN_EVENT_QUEUE_SIZE={m_q.group(1)} (>= 67), one 10x7 kscan-gpio-matrix (no I2C), kscan0 wakeup-source, per-node debounce, USB-suspend charge gating and Hall wake")

    dtsi_nc = re.sub(r"/\*.*?\*/", "", dtsi, flags=re.S)
    map_m = re.search(r"map\s*=\s*<([^>]+)>;", dtsi_nc, re.S)
    rc_pairs = [(int(r), int(c)) for r, c in re.findall(r"RC\((\d+)\s*,\s*(\d+)\)", map_m.group(1))]
    if len(rc_pairs) != 67 or len(set(rc_pairs)) != 67:
        fail(f"fold60.dtsi transform expected 67 unique RC entries (62 main + 4 aux + 1 Hall), got {len(rc_pairs)} ({len(set(rc_pairs))} unique)")
    phys_count = len(re.findall(r"<&key_physical_attrs\b", dtsi))
    if phys_count != 67:
        fail(f"fold60.dtsi physical_layout has {phys_count} entries, expected 67 (62 main + 4 aux + 1 Hall)")
    for aux_pos in [
        "50  50  900  116       0  925  141",
        "50  50  900  181       0  925  206",
        "50  50  900  246       0  925  271",
        "50  50 1040   10       0 1065   35",
        "50  50  654  316       0  679  341",
    ]:
        if aux_pos not in dtsi:
            fail(f"fold60.dtsi missing PCB-aligned SW_AUX/Hall physical_layout entry: {aux_pos!r}")
    ok("fold60.dtsi maps all 67/67 matrix slots (62 main + 4 SW_AUX + 1 Hall) & 67 PCB-aligned physical_layout entries")

    for req in [
        "hall_soft_off: hall_soft_off", "&macro_tap &soft_off", "&hall_soft_off",
        "combo_left_bootloader", "combo_left_studio_unlock",
    ]:
        if req not in keymap:
            fail(f"fold60.keymap missing required behavior/combo: {req!r}")
    for forbidden in ["HALL_OFF", "hall_fold_sleep", "hold-time-ms"]:
        if forbidden in keymap:
            fail(f"fold60.keymap still contains superseded Hall entry {forbidden!r}")
    if "250 ms" in keymap:
        fail("fold60.keymap still has stale '250 ms' comment!")
    keymap_nc = re.sub(r"/\*.*?\*/", "", keymap, flags=re.S)
    keymap_nc = re.sub(r"//[^\n]*", "", keymap_nc)
    km_m = re.search(r"\bkeymap\s*\{(.*)\}\s*;", keymap_nc, re.S)
    if not km_m:
        fail("fold60.keymap missing keymap { ... } node!")
    layers = re.findall(r"bindings\s*=\s*<([^>]+)>;", km_m.group(1), re.S)
    if len(layers) != 6:
        fail(f"Expected 6 keymap layers (Hands Down Neu + Arensito + Lower/Adjust + Colemak/QWERTY), got {len(layers)}")
    for idx, body in enumerate(layers):
        n_bind = len(re.findall(r"&[a-zA-Z_]\w*", body))
        if n_bind != 67:
            fail(f"Keymap layer {idx} has {n_bind} bindings, expected 67")
    ok(f"fold60.keymap defines {len(layers)} layers + Hall &soft_off tap macro + 2 Left-only recovery combos, 67 bindings/layer")


def verify_gpio_vs_board():
    """Cross-check every matrix/charger GPIO in the DTS against the E73 pad that carries the net on the real board."""
    from kicad_io import parse_kicad_pcb
    fp_js = _read(os.path.join(ROOT, "ergogen/footprints/custom/e73_2g4m08s1c.js"))
    pad_gpio = {f"P{port}.{int(pin):02d}": pad for pad, port, pin in
                re.findall(r"P(\d+):\s*\{[^}]*\},\s*//\s*P(\d)\.(\d+)", fp_js)}
    left = parse_kicad_pcb(os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb"))
    e73 = next(f for f in left["fps"] if "E73-2G4M08S1C" in f["name"])
    pad_net = {p["num"]: p["net"] for p in e73["pads"]}
    overlay = re.sub(r"/\*.*?\*/|//[^\n]*", "", _read(os.path.join(ROOT, "zmk/boards/shields/fold60/fold60.overlay")), flags=re.S)
    board_dts = re.sub(r"/\*.*?\*/|//[^\n]*", "", _read(os.path.join(ROOT, "zmk/boards/fold60/fold60_e73/fold60_e73.dts")), flags=re.S)

    def gpios(text, prop):
        m = re.search(prop + r"\s*=\s*(.*?);", text, re.S)
        if not m:
            fail(f"Missing {prop}")
        return [f"P{port}.{int(pin):02d}" for port, pin in re.findall(r"<&gpio(\d)\s+(\d+)\b", m.group(1))]

    want = {
        "row-gpios": [f"LR{i}" for i in range(5)] + [f"RR{i}" for i in range(5)],
        "col-gpios": [f"LC{i}" for i in range(7)],
    }
    for prop, nets in want.items():
        got = [pad_net.get(pad_gpio.get(g, "?"), "?") for g in gpios(overlay, prop)]
        if got != nets:
            fail(f"fold60.overlay {prop} land on E73 nets {got}, expected {nets}")
    # chg-en drives the Q_CHG1 gate (CHG_EN), never PROG itself: PROG floats up to VBUS when the charger is off.
    chg = [pad_net.get(pad_gpio.get(g, "?"), "?") for g in gpios(board_dts, "chg-en-gpios")]
    if chg != ["CHG_EN"]:
        fail(f"fold60_e73.dts chg-en-gpios lands on {chg}, expected CHG_EN")
    chg_prop = re.search(r"chg-en-gpios\s*=\s*(.*?);", board_dts, re.S)
    if not chg_prop or not re.fullmatch(
        r"\s*<&gpio\d+\s+\d+\s+(?:GPIO_ACTIVE_HIGH|\(\s*GPIO_ACTIVE_HIGH\s*\))>\s*",
        chg_prop.group(1),
    ):
        fail("fold60_e73.dts chg-en-gpios must be GPIO_ACTIVE_HIGH (gate high = charging)")
    # Rows drive LOW through the diodes, so they must be ACTIVE_LOW; columns read LOW against a pull-up.
    if len(re.findall(r"GPIO_ACTIVE_LOW>", re.search(r"row-gpios\s*=\s*(.*?);", overlay, re.S).group(1))) != 10:
        fail("fold60.overlay row-gpios must all be GPIO_ACTIVE_LOW")
    if len(re.findall(r"GPIO_ACTIVE_LOW \| GPIO_PULL_UP", re.search(r"col-gpios\s*=\s*(.*?);", overlay, re.S).group(1))) != 7:
        fail("fold60.overlay col-gpios must all be (GPIO_ACTIVE_LOW | GPIO_PULL_UP)")
    # The shared columns span both halves and the FFC; keep the settle delays the long nets need.
    conf = _read(os.path.join(ROOT, "zmk/boards/shields/fold60/fold60.conf"))
    for knob in ("CONFIG_ZMK_KSCAN_MATRIX_WAIT_BEFORE_INPUTS", "CONFIG_ZMK_KSCAN_MATRIX_WAIT_BETWEEN_OUTPUTS"):
        m = re.search(rf"^{knob}=(\d+)\s*$", conf, re.M)
        if not m or int(m.group(1)) < 5:
            fail(f"fold60.conf needs {knob} >= 5 us for the cross-hinge shared columns")
    ok("DTS row/col GPIOs match the E73 pads on the routed Left board (10 ACTIVE_LOW rows, 7 pulled-up shared cols, 5 us settles, chg-en on CHG_EN)")
