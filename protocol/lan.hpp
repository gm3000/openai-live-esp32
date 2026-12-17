#pragma once
#include <cstddef>
#include <cstdint>

namespace lan {
constexpr int Frame = 960, Header = 5, Tag = 16, Max = Header + Frame + Tag;
enum Kind : uint8_t { Join = 1, Wait, Ready, PCM, Stop, Ping, Event, JoinV2, Signal, Vision, Metrics, LocalVision };
struct Channel;
}
extern "C" {
int sc_mac(const uint8_t *key, const uint8_t *data, size_t size, uint8_t *digest);
lan::Channel *sc_channel(const uint8_t *key, const uint8_t *nonces, int server);
void sc_release(lan::Channel *channel);
int sc_seal(lan::Channel *channel, int kind, const uint8_t *data, size_t size, uint8_t *out);
int sc_open_packet(lan::Channel *channel, const uint8_t *packet, size_t size, uint8_t *out);
}
