// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "esp_err.h"
#include <cstdint>

namespace board {
esp_err_t bench_stream(bool (*running)(), void (*consume)(uint8_t *));
}

namespace hybrid::bench {
enum class Mode { Idle, Live, Speech };
void start(Mode mode);
void stop();
}
