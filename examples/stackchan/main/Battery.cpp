#include "Battery.hpp"
#include "bsp/m5stack_core_s3.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_timer.h"

namespace stackchan {
namespace {
Battery reading;
i2c_master_dev_handle_t pmu = nullptr;

bool read_register(uint8_t reg, uint8_t &value) {
  return i2c_master_transmit_receive(pmu, &reg, 1, &value, 1, 15) == ESP_OK;
}

Battery sample() {
  if (!pmu) {
    auto bus = bsp_i2c_get_handle();
    i2c_device_config_t cfg{};
    cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
    cfg.device_address = 0x34;
    cfg.scl_speed_hz = 400000;
    if (!bus || i2c_master_bus_add_device(bus, &cfg, &pmu) != ESP_OK)
      return {};
  }
  // CoreS3 AXP2101: battery present, current direction, fuel gauge.
  uint8_t status, current, level;
  if (!read_register(0x00, status) || !read_register(0x01, current) ||
      !read_register(0xa4, level))
    return {};
  return decode_battery(status, current, level);
}
} // namespace

void battery_poll() {
  static int64_t next = 0;
  const auto now = esp_timer_get_time();
  if (now < next)
    return;
  auto value = sample();
  if (!next || value.percent != reading.percent || value.charging != reading.charging)
    ESP_LOGI("StackBattery", "percent=%d charging=%d", value.percent, int(value.charging));
  reading = value;
  next = now + (value.percent < 0 ? 5000000 : 15000000);
}
Battery battery() { return reading; }
} // namespace stackchan
