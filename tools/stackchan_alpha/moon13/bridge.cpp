// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
extern "C" int32_t sc_host_check(int32_t duration) {
    return duration == 5000 ? 13 : -1;
}
