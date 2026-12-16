#pragma once
#include "live_esp32.h"
#include "lvgl.h"

namespace stackchan::face {
int drawer_offset();
void init(lv_obj_t *screen, const lv_font_t *font);
bool update(const live_esp32_status_t &state, bool online, bool covered);
void observe(const live_transcript_t &snapshot);
void caption(const char *line, lv_color_t color);
} // namespace stackchan::face
