#include "lan.hpp"
#include "mbedtls/gcm.h"
#include "mbedtls/md.h"
#include "mbedtls/platform_util.h"
#include <cstring>
#include <new>

namespace lan {
struct Channel {
    mbedtls_gcm_context tx{}, rx{};
    uint32_t sent = 0, received = 0;
    ~Channel() {
        mbedtls_gcm_free(&tx);
        mbedtls_gcm_free(&rx);
    }
};
static bool valid(int kind, size_t size) {
    return kind >= Join && kind <= LocalVision && size == ((kind == PCM || kind == Event) ? Frame : 0);
}
}
using namespace lan;
int sc_mac(const uint8_t *key, const uint8_t *data, size_t size, uint8_t *digest) {
    return mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                           key, 32, data, size, digest);
}
Channel *sc_channel(const uint8_t *key, const uint8_t *nonces, int server) {
    auto *ch = new (std::nothrow) Channel;
    if (!ch) return nullptr;
    mbedtls_gcm_init(&ch->tx);
    mbedtls_gcm_init(&ch->rx);
    uint8_t context[33]{}, material[32]{};
    memcpy(context + 1, nonces, 32);
    for (int dir = 0; dir < 2; ++dir) {
        context[0] = dir ? 'S' : 'C';
        auto *cipher = dir == server ? &ch->tx : &ch->rx;
        int rc = sc_mac(key, context, sizeof context, material);
        if (!rc) rc = mbedtls_gcm_setkey(cipher, MBEDTLS_CIPHER_ID_AES, material, 256);
        mbedtls_platform_zeroize(material, sizeof material);
        if (rc) {
            delete ch;
            return nullptr;
        }
    }
    return ch;
}
void sc_release(Channel *ch) { delete ch; }

int sc_seal(Channel *ch, int kind, const uint8_t *data, size_t size, uint8_t *out) {
    if (!valid(kind, size) || ch->sent == UINT32_MAX) return -1;
    uint32_t seq = ++ch->sent;
    out[0] = kind;
    for (int i = 0; i < 4; ++i) out[i+1] = seq >> (24 - i*8);
    uint8_t iv[12]{};
    memcpy(iv + 8, out + 1, 4);
    if (mbedtls_gcm_crypt_and_tag(&ch->tx, MBEDTLS_GCM_ENCRYPT, size,
        iv, sizeof iv, out, Header, size ? data : iv, out + Header,
        Tag, out + Header + size)) return -1;
    return Header + size + Tag;
}
int sc_open_packet(Channel *ch, const uint8_t *packet, size_t size, uint8_t *out) {
    if (size < Header + Tag || !valid(packet[0], size-Header-Tag)) return -1;
    uint32_t seq = 0;
    for (int i = 1; i <= 4; ++i) seq = (seq << 8) | packet[i];
    if (seq <= ch->received) return -1;
    uint8_t iv[12]{};
    memcpy(iv + 8, packet + 1, 4);
    if (mbedtls_gcm_auth_decrypt(&ch->rx, size-Header-Tag, iv, sizeof iv,
        packet, Header, packet+size-Tag, Tag, packet+Header, out)) return -1;
    ch->received = seq;
    return packet[0];
}
