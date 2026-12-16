#pragma once
#include "esp_err.h"
#include <cstddef>
namespace hybrid {
void init_vision();
esp_err_t create_session(void *, const char *, size_t, char *, size_t, size_t *, bool (*)());
}
