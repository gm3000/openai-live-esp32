// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstdint>
namespace alpha_vision {
struct Eyes { bool enabled, locked; int x, y; };
void init();
void update(bool wifi, bool busy, bool live, bool speaking, unsigned mood, unsigned rebuffers);
bool enable(bool on, bool local = false);
bool enabled();
Eyes eyes(uint32_t now);
}
