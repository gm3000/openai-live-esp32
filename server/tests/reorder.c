#include "rtp.h"
#include <stdio.h>
#include <stdlib.h>

static int count;
static void received(uint8_t *data, size_t n, void *ctx) {
    if (n != 1 || data[0] != ++count) abort();
}
static void push(RtpDecoder *d, unsigned id, unsigned ms) {
    uint8_t p[13] = {0x80, PT_OPUS, 0, id};
    p[12] = id;
    if (rtp_decoder_push(d, p, sizeof(p), ms)) abort();
}
int main(void) {
    RtpDecoder d;
    rtp_decoder_init(&d, CODEC_OPUS, received, NULL);
    push(&d, 1, 0);
    for (int i = 3; i <= 24; ++i) push(&d, i, 10);
    rtp_decoder_flush(&d, 109);
    if (count != 1 || d.buffered != 22) return 1;
    push(&d, 2, 109);
    if (count != 24 || d.buffered || d.skipped) return 2;
    push(&d, 26, 120);
    count = 25;
    rtp_decoder_flush(&d, 220);
    if (count != 26 || d.skipped != 1) return 3;
    puts("Mac RTP reorder and deadline passed");
}
