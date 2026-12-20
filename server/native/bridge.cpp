// One session per process. Only the Python session loop calls these functions.
#include "live.h"
#include "peer.h"
#include <opus.h>
#include <cstring>
#include <cstdint>

namespace {
PeerConnection *peer;
live_session_t *session;
OpusEncoder *encoder;
OpusDecoder *decoder;
uint16_t stream;
int fault;
uint32_t skipped;
uint64_t opus_bytes;
using Sink = void (*)(int, const void *, size_t);
Sink emit;

int send_json(void *, const char *data, size_t len) {
    return peer_connection_datachannel_send_sid(peer, const_cast<char *>(data), len, stream);
}
void event(void *, const char *, const char *data, size_t len) {
    emit(1, data, len);
}
void opened(void *) {
    static char label[] = "oai-events", protocol[] = "";
    if (peer_connection_create_datachannel(peer, DATA_CHANNEL_RELIABLE, 0, 0,
                                          label, protocol) < 0)
        fault = 1;
}
void message(char *data, size_t len, void *, uint16_t sid) {
    const char *label = peer_connection_lookup_sid_label(peer, sid);
    if (!label || strcmp(label, "oai-events") || !len) return;
    stream = sid;
    if (live_session_receive(session, data, len) != LIVE_OK) fault = 2;
}
void audio(uint8_t *data, size_t size, void *) {
    opus_bytes += size;
    int16_t samples[2880];
    // The peer has already waited for potentially reordered packets. Fill
    // short gaps with Opus PLC. Never queue a long silence after a dropout.
    PeerConnectionStats stats{};
    peer_connection_get_stats(peer, &stats);
    uint32_t lost = stats.rtp_playout_gaps - skipped;
    skipped = stats.rtp_playout_gaps;
    for (uint32_t i = 0; i < lost && i < 6; ++i) {
        int count = opus_decode(decoder, nullptr, 0, samples, 480, 0);
        if (count > 0) emit(2, samples, count * sizeof(int16_t));
    }
    int n = opus_decode(decoder, data, size, samples, 2880, 0);
    if (n > 0) emit(0, samples, n * sizeof(int16_t));
    else fault = 3;
}
}

extern "C" {
int sc_open(Sink sink, const char *ip, const char *instructions,
            const char *tools, char *out, size_t capacity) {
    if (peer || peer_init()) return 1;
    emit = sink;
    fault = 0;
    skipped = 0;
    opus_bytes = 0;
    int err;
    encoder = opus_encoder_create(24000, 1, OPUS_APPLICATION_VOIP, &err);
    decoder = opus_decoder_create(24000, 1, &err);
    if (!encoder || !decoder) return 2;
    opus_encoder_ctl(encoder, OPUS_SET_BITRATE(24000));
    live_config_t config{};
    config.model = "gpt-live-1.1";
    config.voice = "marin";
    config.instructions = instructions;
    config.send = send_json;
    config.on_event = event;
    config.responses_model = "gpt-6-luna";
    config.responses_instructions = "Use get_host_status for host checks. Only on explicit tracking requests use set_tracking if available. Never infer a face lock. If set_expression is available, call it once per requested reaction. Default 4000 ms and intensity 0.8. Never retry a skipped gesture. Report only actual results in Mandarin.";
    config.responses_tools_json = tools;
    config.wake_on_speech = true;
    config.idle_timeout_s = 30;
    if (live_session_create(&config, &session) != LIVE_OK) return 3;
    PeerConfiguration pc{};
    pc.local_address = ip;
    pc.audio_codec = CODEC_OPUS;
    pc.datachannel = DATA_CHANNEL_STRING;
    pc.onaudiotrack = audio;
    peer = peer_connection_create(&pc);
    if (!peer) return 4;
    peer_connection_ondatachannel(peer, message, opened, nullptr);
    const char *sdp = peer_connection_create_offer(peer);
    if (!sdp) return 5;
    return live_session_offer(session, sdp, out, capacity) == LIVE_OK ? 0 : 6;
}
int sc_answer(const char *data, size_t len) {
    char sdp[LIVE_MAX_SDP_BYTES+1];
    if (live_session_answer(session, 201, data, len, sdp, sizeof sdp) != LIVE_OK)
        return 1;
    return peer_connection_set_remote_description_n(peer, sdp, strlen(sdp), SDP_TYPE_ANSWER);
}
int sc_poll() {
    if (peer_connection_loop(peer)) return -1;
    if (fault) return -10-fault;
    return live_session_state(session);
}
int sc_mic(const char *pcm, size_t bytes, uint32_t timestamp) {
    if (bytes != 960) return -1;
    int16_t samples[480];
    memcpy(samples, pcm, bytes);
    uint8_t packet[1275];
    int n = opus_encode(encoder, samples, 480, packet, sizeof packet);
    return n < 0 ? -1 : peer_connection_send_audio_at(peer, packet, n, timestamp);
}
int sc_result(const char *data, size_t len) {
    return live_session_response_item(session, data, len);
}
int sc_continue() { return live_session_response_create(session); }
int sc_close() { return live_session_close(session); }
uint64_t sc_opus_bytes() { return opus_bytes; }
void sc_stats(uint64_t *out) {
    PeerConnectionStats s{};
    peer_connection_get_stats(peer, &s);
    out[0] = s.accepted_rtp;
    out[1] = s.rtp_max_gap_ms;
    out[2] = s.rtp_playout_gaps;
    out[3] = s.rtp_reordered;
    out[4] = s.rtp_late_dropped;
}
void sc_free() {
    if (peer) peer_connection_destroy(peer);
    if (session) live_session_destroy(session);
    if (encoder) opus_encoder_destroy(encoder);
    if (decoder) opus_decoder_destroy(decoder);
    peer = nullptr;
    session = nullptr;
    encoder = nullptr;
    decoder = nullptr;
    peer_deinit();
}
}
