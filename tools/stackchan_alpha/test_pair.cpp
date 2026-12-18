// SPDX-License-Identifier: Apache-2.0
#include "lan.hpp"
#include <dlfcn.h>
#include <cassert>
#include <cstring>
#include <cstdio>

int main(int argc, char **argv) {
    assert(argc == 2);
    void *lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    assert(lib);
#define SERVER(name) auto server_##name = reinterpret_cast<decltype(&name)>(dlsym(lib,#name)); assert(server_##name)
    SERVER(sc_channel);
    SERVER(sc_mac);
    SERVER(sc_open_packet);
    SERVER(sc_seal);
    SERVER(sc_release);
    uint8_t key[32]{1}, nonces[32]{2}, a[32], b[32];
    assert(!sc_mac(key, nonces, 32, a));
    assert(!server_sc_mac(key, nonces, 32, b));
    assert(!memcmp(a, b, 32));
    auto *client = sc_channel(key, nonces, 0);
    auto *server = server_sc_channel(key, nonces, 1);
    assert(client && server);
    uint8_t wire[lan::Max], raw[lan::Frame]{42}, out[lan::Frame];
    int n = sc_seal(client, lan::Signal, nullptr, 0, wire);
    assert(n == 21 && server_sc_open_packet(server, wire, n, out) == lan::Signal);
    n = sc_seal(client, lan::Event, raw, sizeof raw, wire);
    assert(n == lan::Max && server_sc_open_packet(server, wire, n, out) == lan::Event);
    assert(!memcmp(raw, out, sizeof raw));
    n = server_sc_seal(server, lan::Event, raw, sizeof raw, wire);
    assert(n == lan::Max);
    wire[n-1] ^= 1;
    assert(sc_open_packet(client, wire, n, out) < 0);
    wire[n-1] ^= 1;
    assert(sc_open_packet(client, wire, n, out) == lan::Event);
    assert(!memcmp(raw, out, sizeof raw));
    assert(sc_open_packet(client, wire, n, out) < 0);
    server_sc_release(server);
    sc_release(client);
    puts("PSA / host: HMAC, Signal, two-way Event, tamper and replay passed");
}
