// Link test only. Keep the real entry points through --gc-sections without
// initializing a peripheral, creating a session or embedding any credentials.
#include "live_esp32.h"
#include "esp_idf_version.h"
#include "mbedtls/build_info.h"

static_assert(ESP_IDF_VERSION_MAJOR == 6 && ESP_IDF_VERSION_MINOR == 1);
static_assert(MBEDTLS_VERSION_NUMBER == 0x04010200);
#ifndef CONFIG_IDF_TARGET_ESP32S3
#error Expected StackChan ESP32-S3
#endif

extern "C" void app_main() {
    auto volatile init = &live_esp32_init;
    auto volatile start = &live_esp32_start;
    auto volatile stop = &live_esp32_stop;
    auto volatile status = &live_esp32_status;
    (void)init;
    (void)start;
    (void)stop;
    (void)status;
}
