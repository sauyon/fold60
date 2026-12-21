/*
 * Copyright (c) 2026 fold60 contributors
 * SPDX-License-Identifier: MIT
 *
 * Soft-off waker for the Hall fold sensor. Stock zmk,gpio-key-wakeup-trigger
 * arms GPIO_INT_LEVEL_ACTIVE with GPIOTE_IRQn live. If the lid is already open,
 * the ISR either runs kscan_hall's stale callback (which clears SENSE, leaving
 * no wake source) or spins forever, because nrfx re-arms level SENSE after
 * each handler call.
 *
 * This waker masks GPIOTE_IRQn first. System OFF wakes from GPIO DETECT, not
 * from the IRQ, so the mask is never undone. If the lid is already open, it
 * reboots instead of powering off.
 */

#define DT_DRV_COMPAT fold60_hall_soft_off_waker

#include <zephyr/device.h>
#include <zephyr/devicetree.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/irq.h>
#include <zephyr/pm/device.h>
#include <zephyr/sys/reboot.h>

BUILD_ASSERT(IS_ENABLED(CONFIG_PM_DEVICE), "Hall soft-off waker needs CONFIG_PM_DEVICE");

struct hall_waker_config {
    struct gpio_dt_spec gpio;
};

static int hall_waker_init(const struct device *dev) {
    /* Start suspended so idle sleep skips us; only zmk_pm_soft_off() resumes wakers. */
    pm_device_init_suspended(dev);
    return 0;
}

static int hall_waker_pm_action(const struct device *dev, enum pm_device_action action) {
    const struct hall_waker_config *cfg = dev->config;

    switch (action) {
    case PM_DEVICE_ACTION_SUSPEND:
        return 0;
    case PM_DEVICE_ACTION_RESUME:
        break;
    default:
        return -ENOTSUP;
    }

    irq_disable(DT_IRQN(DT_NODELABEL(gpiote)));

    int ret = gpio_pin_configure_dt(&cfg->gpio, GPIO_INPUT);
    if (ret == 0) {
        ret = gpio_pin_interrupt_configure_dt(&cfg->gpio, GPIO_INT_LEVEL_ACTIVE);
    }

    /*
     * SENSE is armed now. If the lid opens after this read, DETECT is already
     * set and System OFF wakes at once. If it is open now, or arming failed,
     * reboot: the board comes back up open and stays on.
     */
    if (ret < 0 || gpio_pin_get_dt(&cfg->gpio) != 0) {
        sys_reboot(SYS_REBOOT_COLD);
    }

    return 0;
}

#define HALL_WAKER_INST(n)                                                                         \
    static const struct hall_waker_config hall_waker_cfg_##n = {                                   \
        .gpio = GPIO_DT_SPEC_INST_GET(n, gpios),                                                   \
    };                                                                                             \
    PM_DEVICE_DT_INST_DEFINE(n, hall_waker_pm_action);                                             \
    DEVICE_DT_INST_DEFINE(n, hall_waker_init, PM_DEVICE_DT_INST_GET(n), NULL,                      \
                          &hall_waker_cfg_##n, POST_KERNEL, CONFIG_KERNEL_INIT_PRIORITY_DEFAULT,   \
                          NULL);

DT_INST_FOREACH_STATUS_OKAY(HALL_WAKER_INST)
