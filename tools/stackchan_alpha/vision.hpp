// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstdint>
#include <cstddef>
#include "esp_err.h"
namespace alpha_vision {
struct Eyes { bool enabled, locked; int x, y; };
void init();
void notify_nod();
esp_err_t snapshot(void *, uint8_t *, size_t, size_t *);
uint8_t *take_preview();
void release_preview(uint8_t *);
void notify_receipt();
void update(bool wifi, bool busy, bool live, bool speaking, unsigned mood, unsigned rebuffers, unsigned lost, unsigned stalls, unsigned cycles);
bool enable(bool on, bool local = false);
bool enabled();
Eyes eyes(uint32_t now);
}
