#include "lan.hpp"
#ifdef STACKCHAN_PSA_LAN
#include <psa/crypto.h>
#else
#include "mbedtls/gcm.h"
#include "mbedtls/md.h"
#endif
#include "mbedtls/platform_util.h"
#include <cstring>
#include <new>

namespace lan {
struct Channel {
#ifdef STACKCHAN_PSA_LAN
    mbedtls_svc_key_id_t tx{}, rx{};
#else
    mbedtls_gcm_context tx{}, rx{};
#endif
    uint32_t sent = 0, received = 0;
    ~Channel() {
#ifdef STACKCHAN_PSA_LAN
        psa_destroy_key(tx);
        psa_destroy_key(rx);
#else
        mbedtls_gcm_free(&tx);
        mbedtls_gcm_free(&rx);
#endif
    }
};
static bool valid(int kind, size_t size) {
    return kind >= Join && kind <= LocalVision && size == ((kind == PCM || kind == Event) ? Frame : 0);
}
}
using namespace lan;
int sc_mac(const uint8_t *key, const uint8_t *data, size_t size, uint8_t *digest) {
#ifdef STACKCHAN_PSA_LAN
    if (psa_crypto_init() != PSA_SUCCESS) return -1;
    psa_key_attributes_t attr = PSA_KEY_ATTRIBUTES_INIT;
    constexpr auto alg = PSA_ALG_HMAC(PSA_ALG_SHA_256);
    psa_set_key_type(&attr, PSA_KEY_TYPE_HMAC);
    psa_set_key_usage_flags(&attr, PSA_KEY_USAGE_SIGN_MESSAGE);
    psa_set_key_algorithm(&attr, alg);
    mbedtls_svc_key_id_t id{};
    if (psa_import_key(&attr, key, 32, &id) != PSA_SUCCESS) return -1;
    size_t written = 0;
    int rc = psa_mac_compute(id, alg, data, size, digest, 32, &written);
    psa_destroy_key(id);
    return rc == PSA_SUCCESS && written == 32 ? 0 : -1;
#else
    return mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                           key, 32, data, size, digest);
#endif
}
Channel *sc_channel(const uint8_t *key, const uint8_t *nonces, int server) {
    auto *ch = new (std::nothrow) Channel;
    if (!ch) return nullptr;
#ifndef STACKCHAN_PSA_LAN
    mbedtls_gcm_init(&ch->tx);
    mbedtls_gcm_init(&ch->rx);
#endif
    uint8_t context[33]{}, material[32]{};
    memcpy(context + 1, nonces, 32);
    for (int dir = 0; dir < 2; ++dir) {
        context[0] = dir ? 'S' : 'C';
        auto *cipher = dir == server ? &ch->tx : &ch->rx;
        int rc = sc_mac(key, context, sizeof context, material);
#ifdef STACKCHAN_PSA_LAN
        psa_key_attributes_t attr = PSA_KEY_ATTRIBUTES_INIT;
        psa_set_key_type(&attr, PSA_KEY_TYPE_AES);
        psa_set_key_usage_flags(&attr, dir == server ? PSA_KEY_USAGE_ENCRYPT : PSA_KEY_USAGE_DECRYPT);
        psa_set_key_algorithm(&attr, PSA_ALG_GCM);
        if (!rc) rc = psa_import_key(&attr, material, sizeof material, cipher);
#else
        if (!rc) rc = mbedtls_gcm_setkey(cipher, MBEDTLS_CIPHER_ID_AES, material, 256);
#endif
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
#ifdef STACKCHAN_PSA_LAN
    size_t written = 0;
    if (psa_aead_encrypt(ch->tx, PSA_ALG_GCM, iv, sizeof iv, out, Header,
                         size ? data : iv, size, out + Header, size + Tag, &written)
        != PSA_SUCCESS || written != size + Tag) return -1;
#else
    if (mbedtls_gcm_crypt_and_tag(&ch->tx, MBEDTLS_GCM_ENCRYPT, size,
        iv, sizeof iv, out, Header, size ? data : iv, out + Header,
        Tag, out + Header + size)) return -1;
#endif
    return Header + size + Tag;
}
int sc_open_packet(Channel *ch, const uint8_t *packet, size_t size, uint8_t *out) {
    if (size < Header + Tag || !valid(packet[0], size-Header-Tag)) return -1;
    uint32_t seq = 0;
    for (int i = 1; i <= 4; ++i) seq = (seq << 8) | packet[i];
    if (seq <= ch->received) return -1;
    uint8_t iv[12]{};
    memcpy(iv + 8, packet + 1, 4);
#ifdef STACKCHAN_PSA_LAN
    size_t written = 0;
    if (psa_aead_decrypt(ch->rx, PSA_ALG_GCM, iv, sizeof iv, packet, Header,
                         packet + Header, size - Header, out, size - Header - Tag, &written)
        != PSA_SUCCESS || written != size - Header - Tag) return -1;
#else
    if (mbedtls_gcm_auth_decrypt(&ch->rx, size-Header-Tag, iv, sizeof iv,
        packet, Header, packet+size-Tag, Tag, packet+Header, out)) return -1;
#endif
    ch->received = seq;
    return packet[0];
}
