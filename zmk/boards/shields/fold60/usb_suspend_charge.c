/*
 * Copyright (c) 2026 fold60 contributors
 * SPDX-License-Identifier: MIT
 *
 * Stop LiPo charging while a USB host has the bus suspended (USB 2.0: <= 2.5 mA from VBUS).
 *
 * chg-en drives the gate of Q_CHG1, the low-side FET under R_PROG1. High charges; low floats PROG
 * and the MCP73831 shuts down. R_CHGEN1 pulls the gate up, so the charger runs whenever this code
 * is not driving the pin (blank MCU, reset, bootloader, soft-off).
 *
 * Only a host that configured us counts: a wall charger or power bank never enumerates, and its
 * idle bus looks suspended. ZMK stores the status and configured flag in its USB status callback;
 * reading them here (not the event payload) gives the latest state even when status changes coalesce.
 *
 * Soft-off releases the pin (PM suspend action below), so the board charges while folded. In System
 * OFF the USB pull-up is off and the host sees a detach.
 */

#include <zephyr/device.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/init.h>
#include <zephyr/logging/log.h>
#include <zephyr/pm/device.h>

#include <zmk/event_manager.h>
#include <zmk/events/usb_conn_state_changed.h>
#include <zmk/usb.h>

LOG_MODULE_DECLARE(zmk, CONFIG_ZMK_LOG_LEVEL);

BUILD_ASSERT(IS_ENABLED(CONFIG_PM_DEVICE), "usb_suspend_charge needs CONFIG_PM_DEVICE to release chg-en on soft-off");

static const struct gpio_dt_spec chg_en = GPIO_DT_SPEC_GET(DT_PATH(zephyr_user), chg_en_gpios);

static void usb_suspend_charge_update(void) {
    bool suspended = zmk_usb_get_status() == USB_DC_SUSPEND && zmk_usb_is_hid_ready();
    int ret = gpio_pin_configure_dt(&chg_en, suspended ? GPIO_OUTPUT_INACTIVE : GPIO_OUTPUT_ACTIVE);

    if (ret < 0) {
        LOG_ERR("chg-en set failed: %d", ret);
    } else {
        LOG_DBG("USB status %d -> charging %s", zmk_usb_get_status(), suspended ? "off" : "on");
    }
}

static int usb_suspend_charge_listener(const zmk_event_t *eh) {
    usb_suspend_charge_update();
    return ZMK_EV_EVENT_BUBBLE;
}

ZMK_LISTENER(usb_suspend_charge, usb_suspend_charge_listener);
ZMK_SUBSCRIPTION(usb_suspend_charge, zmk_usb_conn_state_changed);

static int usb_suspend_charge_pm_action(const struct device *dev, enum pm_device_action action) {
    switch (action) {
    case PM_DEVICE_ACTION_SUSPEND:
        /* Soft-off: hand the gate back to R_CHGEN1 (charging on, no pull-up current). */
        return gpio_pin_configure_dt(&chg_en, GPIO_DISCONNECTED);
    case PM_DEVICE_ACTION_RESUME:
        usb_suspend_charge_update();
        return 0;
    default:
        return -ENOTSUP;
    }
}

static int usb_suspend_charge_init(const struct device *dev) {
    if (!gpio_is_ready_dt(&chg_en)) {
        return -ENODEV;
    }
    return gpio_pin_configure_dt(&chg_en, GPIO_OUTPUT_ACTIVE);
}

PM_DEVICE_DEFINE(chg_en_gate, usb_suspend_charge_pm_action);
DEVICE_DEFINE(chg_en_gate, "chg_en_gate", usb_suspend_charge_init,
              PM_DEVICE_GET(chg_en_gate), NULL, NULL, POST_KERNEL,
              CONFIG_APPLICATION_INIT_PRIORITY, NULL);
