#pragma once
#include <stdint.h>
extern "C" {
int32_t sc_probe();
int32_t sc_cue(int32_t, int32_t, int32_t, int32_t);
int32_t sc_beat(int32_t, int32_t, int32_t);
int32_t sc_state(int32_t, int32_t, int32_t, int32_t);
int32_t sc_strength(int32_t, int32_t, int32_t, int32_t);
int32_t sc_second(int32_t, int32_t);
int32_t sc_points(int32_t, int32_t, int32_t);
int32_t sc_compare(int32_t, int32_t);
int32_t sc_math(int32_t, int32_t, int32_t);
int32_t sc_seconds(int32_t);
int32_t sc_panel_ms(int32_t, int32_t, int32_t);
int32_t sc_host_check(int32_t);
}
