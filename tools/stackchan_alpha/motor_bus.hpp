// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "hal/board/hal_bridge.h"

namespace alpha_motor {
// The official board owns AW9523. Verify both supply outputs without
// reinitializing the display, camera, audio or the I2C bus.
inline i2c_master_dev_handle_t head;
inline bool supply(bool on) {
    if (!head) {
        i2c_device_config_t cfg{};
        cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
        cfg.device_address = 0x58;
        cfg.scl_speed_hz = 100000;
        if (i2c_master_bus_add_device(hal_bridge::board_get_i2c_bus(), &cfg, &head) != ESP_OK)
            return false;
    }
    uint8_t reg = 2, pins[4]{};
    auto read = [&] { return i2c_master_transmit_receive(head, &reg, 1, pins, sizeof pins, 30) == ESP_OK; };
    if (!read()) return false;
    if (on) return (pins[0]&2) && (pins[1]&128) && !(pins[2]&2) && !(pins[3]&128);
    // Secondary shutdown path only if the base VM switch failed.
    uint8_t off[]{reg, uint8_t(pins[0] & ~2u)};
    return i2c_master_transmit(head, off, 2, 30) == ESP_OK && read() && !(pins[0]&2);
}
}
