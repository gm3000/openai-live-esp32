// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "HybridPolicy.hpp"
#include "lan.hpp"
#include "live_voice_secrets.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "lwip/sockets.h"
#include <fcntl.h>
#include <netinet/tcp.h>
#include <unistd.h>
#include <algorithm>
#include <cerrno>
#include <cstring>

namespace hybrid {
namespace {
int64_t ms() { return esp_timer_get_time()/1000; }

struct Exchange {
    bool (*cancelled)();
    Stage stage = Stage::Setup;
    int fd = -1;
    lan::Channel *channel = nullptr;
    int64_t deadline = ms()+5000;
    uint8_t wire[lan::Max]{}, plain[lan::Frame]{};

    ~Exchange() {
        if (channel) sc_release(channel);
        if (fd >= 0) close(fd);
    }

    bool wait(bool write) {
        while (!cancelled() && ms() < deadline) {
            fd_set set;
            FD_ZERO(&set);
            FD_SET(fd, &set);
            timeval timeout{0, 40000};
            int n = select(fd+1, write ? nullptr : &set, write ? &set : nullptr, nullptr, &timeout);
            if (n > 0) return !cancelled();
            if (n < 0 && errno != EINTR) return false;
        }
        return false;
    }

    bool transfer(bool write, size_t length, uint8_t *buffer = nullptr) {
        if (!buffer) buffer = wire;
        size_t pos = 0;
        while (pos < length && wait(write)) {
            int n = write ? send(fd, buffer+pos, length-pos, 0) : recv(fd, buffer+pos, length-pos, 0);
            if (n > 0) pos += n;
            else if (!n || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) return false;
        }
        return pos == length;
    }

    bool authenticate(lan::Kind purpose = lan::Signal) {
        fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(45151);
        int one = 1;
        if (fd < 0 || inet_pton(AF_INET, TERMINAL_HOST, &addr.sin_addr) != 1 ||
            fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ||
            setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one)) return false;
        stage = Stage::Connect;
        if (connect(fd, reinterpret_cast<sockaddr *>(&addr), sizeof addr)) {
            if (errno != EINPROGRESS || !wait(true)) return false;
            int error = 0;
            socklen_t n = sizeof error;
            if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &n) || error) return false;
        }
        uint8_t nonce[16], digest[32];
        esp_fill_random(nonce, sizeof nonce);
        wire[0] = 'H';
        memcpy(wire+1, nonce, sizeof nonce);
        stage = Stage::Setup;
        if (sc_mac(PAIR_KEY, wire, 17, wire+17)) return false;
        stage = Stage::Challenge;
        if (!transfer(true,49) || !transfer(false,65)) return false;
        stage = Stage::Verify;
        if (wire[0] != 'A' || memcmp(wire+1,nonce,16) ||
            sc_mac(PAIR_KEY,wire,33,digest)) return false;
        unsigned diff = 0;
        for (int i=0; i<32; ++i) diff |= digest[i] ^ wire[33+i];
        if (diff) return false;
        channel = sc_channel(PAIR_KEY,wire+1,0);
        if (!channel) return false;
        stage = Stage::Join;
        int n = sc_seal(channel,purpose,nullptr,0,wire);
        return n > 0 && transfer(true,n);
    }

    // Authenticated records: tag, 16-bit total, 8-bit fragment ordinal, JSON.
    static constexpr size_t payload = lan::Frame-4;
    bool offer(const char *data, size_t length) {
        for (size_t i=0; i<length; i+=payload) {
            memset(plain,0,sizeof plain);
            plain[0]='O'; plain[1]=length>>8; plain[2]=length; plain[3]=i/payload;
            memcpy(plain+4,data+i,std::min(length-i,payload));
            if (sc_seal(channel,lan::Event,plain,sizeof plain,wire) != lan::Max ||
                !transfer(true,lan::Max)) return false;
        }
        return true;
    }

    bool answer(char *data, size_t capacity, size_t *size) {
        deadline = ms()+25000;
        size_t total = 0, i = 0;
        do {
            if (!transfer(false,lan::Max) ||
                sc_open_packet(channel,wire,lan::Max,plain) != lan::Event ||
                plain[0] != 'A' || plain[3] != i/payload) return false;
            size_t bytes = (plain[1]<<8) | plain[2];
            if (!bytes || bytes > capacity || (total && total != bytes)) return false;
            total = bytes;
            size_t n = std::min(total-i,payload);
            memcpy(data+i,plain+4,n);
            i += n;
        } while (i < total);
        *size = total;
        return true;
    }
};
} // namespace
} // namespace hybrid
