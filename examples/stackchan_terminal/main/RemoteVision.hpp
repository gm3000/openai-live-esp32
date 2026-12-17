#pragma once
#include <cstdint>
#include "lan.hpp"

namespace stackchan::vision {
constexpr unsigned Pixels = 160 * 120, Chunk = lan::Frame - 6;
constexpr unsigned LastChunk = (Pixels-1)/Chunk;
bool init();
#ifdef STACKCHAN_HYBRID
void release_encoder();
#endif
bool detect(const uint8_t *rgb, bool (*running)(), uint32_t epoch,
            int &x, int &y, unsigned &count);
bool next(uint8_t *packet);
void retry(const uint8_t *packet);
void receive(const uint8_t *packet);
}
