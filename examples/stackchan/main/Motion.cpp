// SPDX-License-Identifier: Apache-2.0
// Hardware protocol adapted from M5Stack StackChan-BSP and FTServo (MIT).
// See third_party/stackchan/ for notices and the pinned source reference.
#include "Motion.hpp"
#ifdef STACKCHAN_HYBRID
#include "Interaction.hpp"
#endif
#include "Tracking.hpp"
#include "Lights.hpp"
#include "MotionPolicy.hpp"
#include "ExpressionTool.hpp"
#ifdef STACKCHAN_ALPHA
#include "motor_bus.hpp"
#else
#include "bsp/m5stack_core_s3.h"
#endif
#include "driver/uart.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "live_esp32.h"
#include "nvs.h"
#include <atomic>
#include <cstdio>
#include <new>

#ifdef STACKCHAN_ALPHA
#include "Stage.hpp"
#endif
namespace stackchan {
namespace {
constexpr char TAG[] = "StackMotion";
constexpr uart_port_t UART = UART_NUM_1;
i2c_master_dev_handle_t expander = nullptr;
SemaphoreHandle_t bus_lock = nullptr;
std::atomic<bool> ready{false};
int yaw_zero = YAW_ZERO, pitch_zero = PITCH_ZERO;
int servo_min[2]{}, servo_max[2]{1000, 1000};
std::atomic<uint32_t> cancel_epoch{0};
std::atomic<bool> diagnostic_busy{false};

esp_err_t reg_read(uint8_t reg, uint8_t &value) {
  return i2c_master_transmit_receive(expander, &reg, 1, &value, 1, 20);
}
esp_err_t bit(uint8_t reg, bool high) {
  uint8_t value;
  auto err = reg_read(reg, value);
  if (err != ESP_OK)
    return err;
  uint8_t bytes[]{reg, uint8_t(high ? value | 1 : value & ~1)};
  return i2c_master_transmit(expander, bytes, sizeof(bytes), 20);
}
bool power(bool on) { return expander && bit(0x05, on) == ESP_OK; }

bool transact(uint8_t id, uint8_t instruction, const uint8_t *params,
              size_t params_size, uint8_t *data, size_t data_size) {
  uint8_t request[16], reply[14];
  size_t n =
      packet(id, instruction, params, params_size, request, sizeof(request));
  if (!n || data_size > 8)
    return false;
  const int64_t began = esp_timer_get_time();
  if (uart_flush_input(UART) != ESP_OK) {
    ESP_LOGW(TAG, "Servo RX flush failed id=%u", id);
    return false;
  }
  // The validated servo ACK confirms transmission. Waiting separately for
  // TX_DONE is unnecessary and introduces another scheduler-sensitive wait.
  if (uart_write_bytes(UART, request, n) != int(n)) {
    ESP_LOGW(TAG, "Servo write failed id=%u instruction=%u", id, instruction);
    return false;
  }
  const size_t used = receive(
      reply, sizeof(reply), data_size,
      [](uint8_t &byte) { return uart_read_bytes(UART, &byte, 1, 0) == 1; },
      [] { return esp_timer_get_time(); },
      [] { vTaskDelay(pdMS_TO_TICKS(1)); });
  if (!response(reply, used, id, data_size)) {
    ESP_LOGW(TAG,
             "Servo reply rejected id=%u instruction=%u bytes=%u expected=%u "
             "length=%u status=%u reg=%u elapsed_us=%lld",
             id, instruction, unsigned(used), unsigned(data_size + 6),
             used > 3 ? reply[3] : 0, used > 4 ? reply[4] : 0,
             params_size ? unsigned(params[0]) : 0u,
             static_cast<long long>(esp_timer_get_time() - began));
    return false;
  }
  if (data_size)
    memcpy(data, reply + 5, data_size);
  return true;
}
bool read(uint8_t id, uint8_t address, uint8_t *data, size_t size) {
  uint8_t params[]{address, uint8_t(size)};
  return transact(id, 2, params, sizeof(params), data, size);
}
bool torque(uint8_t id, bool enabled) {
  uint8_t params[]{40, uint8_t(enabled)};
  return transact(id, 3, params, sizeof(params), nullptr, 0);
}
bool position(uint8_t id, int raw_position) {
  if (raw_position < 0 || raw_position > 1000)
    return false;
  // Big-endian words: position, time (20 ms), speed (0 = use time).
  uint8_t params[]{
      42, uint8_t(raw_position >> 8), uint8_t(raw_position), 0, 20, 0, 0};
  return transact(id, 3, params, sizeof(params), nullptr, 0);
}
bool feedback(uint8_t id, Feedback &f) {
  uint8_t bytes[8];
  f.valid = read(id, 56, bytes, sizeof(bytes));
  if (!f.valid)
    return false;
  f.position = (bytes[0] << 8) | bytes[1];
  int load = (bytes[4] << 8) | bytes[5];
  f.load = load & 0x3ff;
  f.temperature = bytes[7];
  const bool safe = !f.issue();
  if (!safe)
    ESP_LOGE(TAG, "Unsafe servo feedback id=%u raw=%d load=%d temperature=%d",
             id, f.position, f.load, f.temperature);
  return safe;
}
bool release(bool fault) {
  bool first = torque(1, false), second = torque(2, false);
  if (fault || !first || !second) {
    bool off = power(false);
    if (!off) {
      // Independent head-side switch if the base expander does not respond.
#ifdef STACKCHAN_ALPHA
      off = alpha_motor::supply(false);
#else
      auto *io = bsp_io_expander_init();
      off = io &&
            esp_io_expander_set_level(io, IO_EXPANDER_PIN_NUM_1, 0) == ESP_OK;
#endif
    }
    ready = false;
#ifdef STACKCHAN_ALPHA
    face::gestures_enabled = false;
    face::nod_ticket.cancel();
#endif
    if (off)
      ESP_LOGW(TAG,
               "Motor power disabled; reboot required before more movement");
    else
      ESP_LOGE(
          TAG,
          "Motor shutdown not confirmed; disconnect power before inspection");
    return false;
  }
  return true;
}
bool measured(Feedback &yaw, Feedback &pitch) {
  return feedback(1, yaw) && feedback(2, pitch);
}
void report(char *out, size_t cap, const Feedback &yaw, const Feedback &pitch) {
  snprintf(
      out, cap,
      "{\"yaw_degrees\":%.2f,\"pitch_degrees\":%.2f,\"yaw_temperature_c\":%d,"
      "\"pitch_temperature_c\":%d,\"yaw_load\":%d,\"pitch_load\":%d}",
      degrees(yaw.position, yaw_zero), degrees(pitch.position, pitch_zero),
      yaw.temperature, pitch.temperature, yaw.load, pitch.load);
}
} // namespace
bool motor_ready() { return ready.load(); }

void cancel_motion() {
  face::nod_ticket.cancel();
  ++cancel_epoch;
#ifdef STACKCHAN_FACE
  tracking::enable(false);
#endif
}

void init() {
  bus_lock = xSemaphoreCreateMutex();
  if (!bus_lock)
    return;
  i2c_device_config_t device{};
  device.dev_addr_length = I2C_ADDR_BIT_LEN_7;
  device.device_address = 0x6f;
  device.scl_speed_hz = 100000;
#ifdef STACKCHAN_ALPHA
  auto bus = hal_bridge::board_get_i2c_bus();
#else
  auto bus = bsp_i2c_get_handle();
#endif
  if (i2c_master_bus_add_device(bus, &device, &expander) !=
      ESP_OK)
    return;
  uint8_t version = 0;
  for (unsigned retry = 0; retry < 6; ++retry) {
    if (reg_read(2, version) == ESP_OK && version && version != 0xff)
      break;
    vTaskDelay(pdMS_TO_TICKS(200));
  }
  if (!version || version == 0xff || !power(false) || bit(3, true) != ESP_OK ||
      bit(0x0b, false) != ESP_OK || bit(9, true) != ESP_OK) {
    ESP_LOGW(TAG, "StackChan base not detected; voice/camera remain available");
    return;
  }
#ifdef STACKCHAN_ALPHA
  if (!alpha_motor::supply(true)) {
#else
  // The CoreS3 BSP resets AW9523 outputs, including the 5 V boost and
  // M-Bus supply that power the base. Enable boost before BUS_OUT_EN, while
  // the base's separate VM switch is still off. Use the BSP's cached handle
  // so later display/camera operations preserve these bits.
  auto *head_io = bsp_io_expander_init();
  if (!head_io ||
      esp_io_expander_set_dir(head_io,
                              IO_EXPANDER_PIN_NUM_15 | IO_EXPANDER_PIN_NUM_1,
                              IO_EXPANDER_OUTPUT) != ESP_OK ||
      esp_io_expander_set_level(head_io, IO_EXPANDER_PIN_NUM_15, 1) != ESP_OK ||
      esp_io_expander_set_level(head_io, IO_EXPANDER_PIN_NUM_1, 1) != ESP_OK) {
#endif
    ESP_LOGE(TAG, "Cannot enable base 5 V supply");
    return;
  }
  lights_init(expander);
  // Read factory calibration without rewriting its namespace or servo EEPROM.
  nvs_handle_t nvs;
  const auto opened = nvs_open("servo", NVS_READONLY, &nvs);
  if (opened != ESP_OK && opened != ESP_ERR_NVS_NOT_FOUND) {
    ESP_LOGE(TAG, "Cannot read factory calibration; movement disabled");
    return;
  }
  if (opened == ESP_OK) {
    int32_t y = YAW_ZERO, p = PITCH_ZERO;
    const auto yr = nvs_get_i32(nvs, "zero_pos_1", &y);
    const auto pr = nvs_get_i32(nvs, "zero_pos_2", &p);
    nvs_close(nvs);
    if ((yr != ESP_OK && yr != ESP_ERR_NVS_NOT_FOUND) ||
        (pr != ESP_OK && pr != ESP_ERR_NVS_NOT_FOUND) ||
        !calibration_valid(y, p)) {
      ESP_LOGE(TAG, "Invalid saved servo calibration; movement disabled");
      return;
    }
    yaw_zero = y;
    pitch_zero = p;
  }
  uart_config_t uart{};
  uart.baud_rate = 1000000;
  uart.data_bits = UART_DATA_8_BITS;
  uart.parity = UART_PARITY_DISABLE;
  uart.stop_bits = UART_STOP_BITS_1;
  uart.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
  uart.source_clk = UART_SCLK_DEFAULT;
  if (uart_driver_install(UART, 256, 0, 0, nullptr, 0) != ESP_OK)
    return;
  if (uart_param_config(UART, &uart) != ESP_OK ||
      uart_set_pin(UART, 6, 7, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE) !=
          ESP_OK ||
      !power(true)) {
    power(false);
    return;
  }
  vTaskDelay(pdMS_TO_TICKS(200));
  uint8_t vm = 0, mode = 0;
  reg_read(5, vm);
  reg_read(3, mode);
  ESP_LOGI(TAG, "VM output=%02x mode=%02x", vm, mode);
  for (uint8_t id = 1; id <= 2; ++id) {
    uint8_t diagnostic[6]{};
    bool found = false;
    for (int retry = 0; retry < 5 && !found; ++retry) {
      found = read(id, 3, diagnostic, 6);
      if (!found)
        vTaskDelay(pdMS_TO_TICKS(200));
    }
    ESP_LOGI(
        TAG,
        "Servo probe id=%u found=%d registers=%02x,%02x,%02x,%02x,%02x,%02x",
        id, found, diagnostic[0], diagnostic[1], diagnostic[2], diagnostic[3],
        diagnostic[4], diagnostic[5]);
  }
  for (uint8_t id = 1; id <= 2; ++id) {
    uint8_t deadband[2]{};
    if (read(id, 26, deadband, 2))
      ESP_LOGI(TAG, "Servo id=%u deadband=%u,%u", id, deadband[0], deadband[1]);
  }
  bool ok = torque(1, false);
  ok = torque(2, false) && ok;
  ESP_LOGI(TAG, "Base version=%u calibration=%d,%d torque_off=%d", version,
           yaw_zero, pitch_zero, ok);
  // Refuse continuous-rotation mode; never unlock/write servo EEPROM.
  for (uint8_t id = 1; id <= 2 && ok; ++id) {
    uint8_t limits[4];
    ok = read(id, 9, limits, 4);
    if (ok)
      ESP_LOGI(TAG, "Servo id=%u limits=%u,%u", id,
               (limits[0] << 8) | limits[1], (limits[2] << 8) | limits[3]);
    if (ok) {
      servo_min[id - 1] = (limits[0] << 8) | limits[1];
      servo_max[id - 1] = (limits[2] << 8) | limits[3];
      ok = valid_servo_limits(servo_min[id - 1], servo_max[id - 1]);
    }
  }
  Feedback yaw{}, pitch{};
  ok = ok && measured(yaw, pitch);
  if (!ok) {
    release(true);
    return;
  }
  ready = true;
  ESP_LOGI(TAG, "Base detected version=%u zeros=%d,%d raw=%d,%d torque=off",
           version, yaw_zero, pitch_zero, yaw.position, pitch.position);
}

static esp_err_t perform(const tracking::Offset *follow, const char *name, const char *arguments,
                       char *out, size_t cap, bool (*cancelled)(void *),
                       void *context, bool listening_nod = false
#ifdef STACKCHAN_ALPHA
                       , unsigned story_slot = behavior::slots
#endif
                       ) {
  if (!out || cap < 128 || !name || !arguments || !cancelled)
    return ESP_ERR_INVALID_ARG;
  out[0] = 0;
  const uint32_t epoch = cancel_epoch.load();
  face::Gesture gesture = face::Gesture::None;
  unsigned amplitude = 100, hold_ms = 0;
#ifdef STACKCHAN_ALPHA
  unsigned slot=behavior::slots;
  const unsigned turn=behavior::turn.load();
  auto interrupted=[&]{return !listening_nod && gesture!=face::Gesture::None && turn!=behavior::turn.load();};
#else
  auto interrupted=[] {return false;};
#endif
#ifdef STACKCHAN_FACE
#ifdef STACKCHAN_ALPHA
  if (story_slot<behavior::slots) {
    slot=story_slot;
    gesture=face::Gesture::Sequence;
    amplitude=65;
    hold_ms=3000;
  } else
#endif
  if (listening_nod) {
    gesture = face::Gesture::MicroNod;
    amplitude = 40;
    hold_ms = 2000;
  } else if (!strcmp(name, "set_expression")) {
    face::Expression request;
    if (!face::parse_expression(arguments, request)) {
      snprintf(out, cap, "Invalid expression parameters.");
      return ESP_ERR_INVALID_ARG;
    }
    if (!face::chat_active.load() || cancelled(context) || cancel_epoch.load() != epoch) {
      snprintf(out, cap, "Expression cancelled.");
      return ESP_ERR_INVALID_STATE;
    }
    const bool nod = request.gesture == face::Gesture::ListenNod;
    // Retire the old face before publishing the next motion permission.
    face::pending.store(0);
    bool can_listen=tracking::available.load();
#ifdef STACKCHAN_ALPHA
    can_listen=can_listen && behavior::listener_ready.load();
#endif
    const unsigned ticket = face::nod_ticket.arm(nod && request.intensity &&
        face::gestures_enabled.load() && can_listen && ready.load());
    face::armed_nod = ticket;
    if (nod && !ticket) request.gesture = face::Gesture::ListenNext;
    face::pending.store(face::pack(request));
#ifdef STACKCHAN_HYBRID
    ESP_LOGI(TAG, "Plan gaze=%u next=%s next_gaze=%u carry_s=%u",
             unsigned(request.gaze), face::palette[unsigned(request.next)].name,
             unsigned(request.next_gaze), face::tails[request.tail]);
#endif
    ESP_LOGI(TAG, "Expression=%s intensity=%u duration_ms=%u gesture=%u",
             face::palette[unsigned(request.mood)].name, request.intensity,
             request.duration, unsigned(request.gesture));
    if (face::delayed(request.gesture)) {
      ++face::planned;
      snprintf(out, cap, "%s", ticket ? "Silent face and conditional micro nod queued once. No spoken confirmation." :
               "Silent face queued for next user turn. No movement or spoken confirmation.");
      return ESP_OK;
    }
    gesture = request.gesture;
#ifdef STACKCHAN_ALPHA
    slot=request.slot;
#endif
#ifdef STACKCHAN_HYBRID
    amplitude = request.intensity;
    hold_ms = request.duration;
    if (!amplitude) gesture = face::Gesture::None;
#endif
    if (gesture == face::Gesture::None || !face::gestures_enabled.load()) {
      snprintf(out, cap, "Expression accepted. %s",
               gesture == face::Gesture::None ? "No gesture requested."
                                              : "Gesture skipped: actions_disabled.");
      return ESP_OK;
    }
#ifdef STACKCHAN_HYBRID
    // Give the eyes a short lead. Do not hold the motor bus during this time.
    if (request.gaze != face::Gaze::Auto) {
      for (int i = 0; i < 6; ++i) {
        if (!face::chat_active || !face::gestures_enabled || cancelled(context) || interrupted() ||
            cancel_epoch.load() != epoch) {
          snprintf(out, cap, "Gesture cancelled before starting.");
          return ESP_ERR_INVALID_STATE;
        }
        vTaskDelay(pdMS_TO_TICKS(40));
      }
    }
#endif
  }
#endif
  const bool acting = gesture != face::Gesture::None;
  Pose target;
  const bool query = !strcmp(name, "get_head_pose");
  const bool center = !strcmp(name, "center_head");
  bool args_ok = acting || follow;
  if (query || center) {
    cJSON *args = cJSON_ParseWithOpts(arguments, nullptr, true);
    args_ok = cJSON_IsObject(args) && !args->child;
    cJSON_Delete(args);
  } else if (!strcmp(name, "look_at"))
    args_ok = parse_pose(arguments, target);
  if (!args_ok) {
    snprintf(out, cap,
             "Invalid arguments: yaw must be an integer -40..40 and pitch "
             "10..60; center/pose take {}.");
    return ESP_ERR_INVALID_ARG;
  }
#ifdef STACKCHAN_HYBRID
  const auto permitted = [&] {
#ifdef STACKCHAN_ALPHA
    return face::gestures_enabled.allows(face::chat_active, follow != nullptr);
#else
    return hybrid::motion_allowed(face::chat_active, face::gestures_enabled);
#endif
  };
  if (!query && !permitted()) {
    snprintf(out, cap, "actions_disabled or conversation inactive");
    return ESP_ERR_INVALID_STATE;
  }
#endif
  if (!bus_lock || xSemaphoreTake(bus_lock, follow ? 0 : pdMS_TO_TICKS(180)) != pdTRUE) {
    snprintf(out, cap, "%s", bus_lock ? "controller_busy" : "controller_unavailable");
    return ESP_ERR_INVALID_STATE;
  }
  struct Unlock {
    ~Unlock() { xSemaphoreGive(bus_lock); }
  } unlock;
  auto stopped = [&] {
#ifdef STACKCHAN_HYBRID
    if (!query && !permitted())
      return true;
#endif
    return cancelled(context) || interrupted() || cancel_epoch.load() != epoch ||
           (acting && (!face::chat_active.load() || !face::gestures_enabled.load()));
  };
  if (!ready || stopped()) {
    snprintf(out, cap, "%s", ready ? "request_cancelled" : "controller_unavailable");
    return ESP_ERR_INVALID_STATE;
  }
  static face::Cooldown cooldown;
  const auto now = esp_timer_get_time();
  if (acting && cooldown.remaining_seconds(now)) {
    snprintf(out, cap, "Expression accepted. Gesture skipped: gesture_rate_limit retry_after_s=%u",
             cooldown.remaining_seconds(now));
    ESP_LOGI(TAG, "%s", out);
    return ESP_OK;
  }
  Feedback yaw{}, pitch{};
  if (!measured(yaw, pitch)) {
    release(true);
    feedback_error(out, cap, yaw, pitch);
    ESP_LOGE(TAG, "%s", out);
    return ESP_FAIL;
  }
  if (query) {
    report(out, cap, yaw, pitch);
    return ESP_OK;
  }
  const double current_yaw = degrees(yaw.position, yaw_zero);
  const double current_pitch = degrees(pitch.position, pitch_zero);
  // Allow a small edge margin for a factory resting pose; never move from an
  // unknown/wrapped yaw or an extreme pitch. No implicit recalibration.
  if (current_yaw < -60 || current_yaw > 60 || current_pitch < -2 ||
      current_pitch > 70) {
    snprintf(out, cap,
             "Current pose is outside the startup envelope; inspect "
             "alignment/calibration before moving.");
    return ESP_ERR_INVALID_STATE;
  }
  if (follow && !tracking::bounded_step(current_yaw, current_pitch, *follow,
                                         target.yaw, target.pitch))
    return ESP_ERR_NOT_SUPPORTED;
  int start_y = yaw.position, start_p = pitch.position;
#ifdef STACKCHAN_HYBRID
  const bool verify_nod = face::is_nod(gesture);
#else
  constexpr bool verify_nod = false;
#endif
#ifdef STACKCHAN_FACE
  const int origin = start_p;
  int bottom = origin, raised = origin;
#endif
  face::Path path;
  if (acting) {
#ifdef STACKCHAN_ALPHA
    if (gesture==face::Gesture::Sequence) {
      if (slot>=behavior::slots || !behavior::library.scores[slot].count) {
        snprintf(out,cap,"Face only. Gesture skipped: template unavailable. Do not retry.");
        return ESP_OK;
      }
      path=face::sequence_path(slot,{start_y,start_p},yaw_zero,pitch_zero,servo_min,servo_max,amplitude);
    } else
#endif
    path = face::gesture_path(gesture, {start_y, start_p}, yaw_zero, pitch_zero,
                              servo_min, servo_max, amplitude, verify_nod);
    if (!path.count) {
#ifdef STACKCHAN_ALPHA
      snprintf(out, cap, "Face only. Gesture skipped: travel limit. Measured yaw=%.2f pitch=%.2f deg. "
               "Suggest saying 请回正. Do not retry or auto-center.", current_yaw, current_pitch);
#else
      snprintf(out, cap, "Face only. Gesture skipped: travel limit. Measured yaw=%.2f pitch=%.2f deg. Do not retry or auto-center.",
               current_yaw, current_pitch);
#endif
      return ESP_OK;
    }
  } else {
    path.points[path.count++] = {raw(target.yaw, yaw_zero),
                                 raw(target.pitch, pitch_zero)};
  }
  const auto segment_ms = [&](int y, int p) {
#ifdef STACKCHAN_ALPHA
    if (gesture==face::Gesture::Sequence) return behavior::curve_ms(y,p)+path.delay;
#endif
    return acting ? face::gesture_duration(y, p, amplitude, hold_ms) : duration_ms(y, p);
  };
  unsigned total = 0;
  face::Point previous{start_y, start_p};
  for (unsigned i = 0; i < path.count; ++i) {
    const auto end = path.points[i];
    if (end.yaw < servo_min[0] || end.yaw > servo_max[0] ||
        end.pitch < servo_min[1] || end.pitch > servo_max[1]) {
      snprintf(out, cap, "Requested pose exceeds the servo's stored position limits.");
      return ESP_ERR_INVALID_ARG;
    }
#ifdef STACKCHAN_ALPHA
    total += path.hold[i];
#endif
    total += segment_ms(end.yaw - previous.yaw, end.pitch - previous.pitch);
    previous = end;
  }
#ifdef STACKCHAN_ALPHA
  if (gesture==face::Gesture::Sequence) {
    const unsigned extra=behavior::tempo(hold_ms,total,path.count);
    path.delay+=extra;
    total+=extra*path.count;
  }
  // Reserve a single short pause for the phrase boundary. Never slow the
  // audio task or wait for speech that might follow the tool receipt.
  const unsigned phrase_ms=gesture==face::Gesture::Sequence && total<=3340 ? 160 : 0;
#endif
  if (total > 3500) {
    snprintf(out, cap, "Requested move exceeds the bounded motion duration.");
    return ESP_ERR_INVALID_ARG;
  }
  if (acting) {
    // A rejected path does not consume the gesture interval.
    cooldown.reserve(esp_timer_get_time());
  }
  bool settle_timeout = false;
  bool ok = !stopped() && position(1, start_y) && !stopped() &&
            position(2, start_p) && !stopped() && torque(1, true) &&
            !stopped() && torque(2, true);
#ifdef STACKCHAN_ALPHA
  const bool skip_stationary = follow != nullptr;
  const int yaw_origin = start_y;
  int left = start_y, right = start_y;
  bool sequence_verified=true;
#else
  constexpr bool skip_stationary = false;
#endif
  const int64_t began = esp_timer_get_time();
  for (unsigned i = 0; ok && !stopped() && i < path.count; ++i) {
    const int end_y = path.points[i].yaw, end_p = path.points[i].pitch;
    const unsigned duration = segment_ms(end_y - start_y, end_p - start_p);
    const auto segment_start = esp_timer_get_time();
    unsigned cycle = 0;
    while (ok && !stopped()) {
      unsigned elapsed = unsigned((esp_timer_get_time() - segment_start) / 1000);
      // Follow already set both positions before enabling torque. Avoid
      // re-sending a stationary axis every tick. Keep both feedback checks.
      const auto target_at = [&](int a,int b,bool vertical) {
#ifdef STACKCHAN_ALPHA
        if (gesture==face::Gesture::Sequence)
          return behavior::curve(a,b,elapsed,duration,vertical);
#else
        (void)vertical;
#endif
        return interpolate(a,b,elapsed,duration);
      };
      ok = ((skip_stationary && start_y == end_y) ||
            position(1, target_at(start_y,end_y,false))) &&
           !stopped() &&
           ((skip_stationary && start_p == end_p) ||
            position(2, target_at(start_p,end_p,true)));
      if (++cycle % 5 == 0)
        ok = ok && !stopped() && measured(yaw, pitch);
      if (!ok || elapsed >= duration)
        break;
      vTaskDelay(pdMS_TO_TICKS(20));
    }
    unsigned settled = 0;
    const int64_t deadline = esp_timer_get_time() + 800000;
    while (ok && !stopped() && esp_timer_get_time() < deadline && settled < 3) {
      uint8_t moving_y = 1, moving_p = 1;
      ok = read(1, 66, &moving_y, 1) && !stopped() && read(2, 66, &moving_p, 1) &&
           !stopped() && measured(yaw, pitch);
      settled = ok && arrived(yaw.position, end_y, moving_y) &&
                        arrived(pitch.position, end_p, moving_p)
                    ? settled + 1
                    : 0;
      vTaskDelay(pdMS_TO_TICKS(20));
    }
    settle_timeout = ok && settled < 3;
    ok = ok && settled >= 3;
#ifdef STACKCHAN_ALPHA
    if (ok && i==0 && gesture==face::Gesture::Sequence) {
      if (slot==behavior::index("peek_l") || slot==behavior::index("peek_r"))
        behavior::peek=true;
      const int64_t until=esp_timer_get_time()+phrase_ms*1000;
      while (ok && !stopped() && behavior::speaking && esp_timer_get_time()<until) {
        vTaskDelay(pdMS_TO_TICKS(20));
        ok=measured(yaw,pitch);
      }
    }
    if (ok && path.hold[i]) {
      const int64_t until=esp_timer_get_time()+path.hold[i]*1000;
      while (ok && !stopped() && esp_timer_get_time()<until) {
        vTaskDelay(pdMS_TO_TICKS(20));
        ok=measured(yaw,pitch);
      }
    }
    if (gesture==face::Gesture::Sequence && ok) {
      sequence_verified=sequence_verified &&
        behavior::reached(yaw_origin,end_y,yaw.position) &&
        behavior::reached(origin,end_p,pitch.position);
    }
    if (gesture == face::Gesture::Shake && ok) {
      if (i == 0) left = yaw.position;
      if (i == 1) right = yaw.position;
    }
#endif
#ifdef STACKCHAN_FACE
    if (verify_nod && ok) {
      if (i == 0) bottom = pitch.position;
      if (i == 1) raised = pitch.position;
    }
#endif
    if (acting && ok)
      ESP_LOGI(TAG, "Gesture=%u segment=%u from_raw=%d,%d target_raw=%d,%d measured_raw=%d,%d",
               unsigned(gesture), i + 1, start_y, start_p, end_y, end_p,
               yaw.position, pitch.position);
    start_y = end_y;
    start_p = end_p;
  }
  bool was_cancelled = stopped();
#ifdef STACKCHAN_ALPHA
  if (acting && was_cancelled)
    ESP_LOGI(TAG, "Cancel sdk=%d interrupt=%d stop=%d awake=%d enabled=%d slot=%u",
             cancelled(context), interrupted(), cancel_epoch.load()!=epoch,
             face::chat_active.load(), face::gestures_enabled.load(), slot);
#endif
  ok = ok && !was_cancelled;
  const bool completed = ok;
  const bool released = release(!ok && !was_cancelled);
  ok = ok && released;
  ESP_LOGI(
      TAG,
      "Move gesture=%u temperature_c=%d,%d final_raw=%d,%d actual=%.2f,%.2f elapsed_ms=%lld ok=%d cancelled=%d",
      unsigned(gesture), yaw.temperature, pitch.temperature, path.points[path.count - 1].yaw,
      path.points[path.count - 1].pitch, degrees(yaw.position, yaw_zero),
      degrees(pitch.position, pitch_zero),
      (esp_timer_get_time() - began) / 1000, ok, was_cancelled);
  if (!ok) {
    if (was_cancelled && released)
      snprintf(out, cap, "Movement cancelled; torque released.");
    else if (was_cancelled || completed)
      snprintf(out, cap, "torque_release_failed. Controller disabled. Inspect before reboot.");
    else if (settle_timeout)
      snprintf(out, cap, "settle_timeout. Controller disabled. Inspect before reboot.");
    else
      feedback_error(out, cap, yaw, pitch);
    ESP_LOGE(TAG, "%s", out);
    return was_cancelled ? ESP_ERR_INVALID_STATE : ESP_FAIL;
  }
  if (acting) {
#ifdef STACKCHAN_FACE
    tracking::yield_head();
#ifdef STACKCHAN_ALPHA
    if (gesture==face::Gesture::Sequence && (!sequence_verified ||
        std::abs(yaw.position-yaw_origin)>8 || std::abs(pitch.position-origin)>8)) {
      snprintf(out,cap,"Sequence incomplete. Torque released. Do not retry or auto-center.");
      return ESP_FAIL;
    }
    if (gesture == face::Gesture::Shake &&
        !face::shake_complete(yaw_origin, left, right, yaw.position)) {
      snprintf(out, cap, "Shake incomplete. Torque released. Do not retry or auto-center.");
      return ESP_FAIL;
    }
#endif
    if (verify_nod) {
      vTaskDelay(pdMS_TO_TICKS(150));
      if (stopped()) {
        snprintf(out, cap, "Nod verification cancelled. Torque released.");
        return ESP_ERR_INVALID_STATE;
      }
      if (!measured(yaw, pitch)) {
        release(true);
        feedback_error(out, cap, yaw, pitch);
        return ESP_FAIL;
      }
      ESP_LOGI(TAG, "Nod origin=%d bottom=%d raised=%d released=%d",
               origin, bottom, raised, pitch.position);
      if (!face::nod_complete(origin, bottom, raised, pitch.position)) {
        snprintf(out, cap, "Nod incomplete. Torque released. Do not retry or auto-center.");
        return ESP_FAIL;
      }
    }
    ++face::movements;
#endif
    snprintf(out, cap, "Expression accepted. Gesture sequence completed, torque released.");
  } else
    report(out, cap, yaw, pitch);
  return ESP_OK;
}

esp_err_t execute_tool(void *, const char *name, const char *arguments,
                       char *out, size_t cap, bool (*cancelled)(void *),
                       void *context) {
#ifdef STACKCHAN_FACE
  face::nod_ticket.cancel();
  // These controls must not wait for the motor bus or issue a pose command.
  const auto control = face::control_request(name);
  if (control != face::Control::Neither) {
    if (!out || cap < 128 || !cancelled)
      return ESP_ERR_INVALID_ARG;
    bool enabled = false;
    if (!face::parse_enabled(arguments, enabled)) {
      snprintf(out, cap, "Expected only a boolean enabled field.");
      return ESP_ERR_INVALID_ARG;
    }
    if (cancelled(context)) {
      snprintf(out, cap, "Request cancelled.");
      return ESP_ERR_INVALID_STATE;
    }
#ifdef STACKCHAN_HYBRID
    if (enabled && !face::chat_active.load()) {
      snprintf(out, cap, "Conversation inactive.");
      return ESP_ERR_INVALID_STATE;
    }
#endif
    if (control == face::Control::Actions) {
      if (enabled && !ready.load()) {
        snprintf(out, cap, "Motor controller unavailable.");
        return ESP_ERR_INVALID_STATE;
      }
      face::gestures_enabled.store(enabled);
    } else {
      if (enabled && !tracking::available.load()) {
        snprintf(out, cap, "Tracking unavailable.");
        return ESP_ERR_INVALID_STATE;
      }
#ifdef STACKCHAN_HYBRID
      // A spoken tracking request always starts with eyes only.
      if (enabled) face::gestures_enabled = false;
#endif
      tracking::enable(enabled);
#ifdef STACKCHAN_ALPHA
      if (tracking::enabled.load() != enabled) {
        snprintf(out, cap, "Tracking change not confirmed.");
        return ESP_ERR_INVALID_STATE;
      }
#endif
    }
    snprintf(out, cap, "{\"actions_enabled\":%s,\"tracking_enabled\":%s}",
             face::gestures_enabled.load() ? "true" : "false",
             tracking::enabled.load() ? "true" : "false");
    ESP_LOGI(TAG, "Control %s %s", name, out);
    return ESP_OK;
  }
  tracking::Pause pause;
#endif
  const auto result = perform(nullptr, name, arguments, out, cap, cancelled, context);
#ifdef STACKCHAN_FACE
  // Only the controller's fixed response, never the caller's tool arguments.
  if (name && !strcmp(name, "set_expression") && arguments && out && cap >= 128 && cancelled)
    ESP_LOGI(TAG, "Expression result=%s %s", esp_err_to_name(result), out);
  if (name && strcmp(name, "get_head_pose") && strcmp(name, "set_expression"))
    tracking::yield_head();
#endif
  return result;
}

#ifdef STACKCHAN_FACE
#ifdef STACKCHAN_HYBRID
#ifdef STACKCHAN_ALPHA
void stage::move(unsigned id) {
  auto stop=[](void *p) {
    if ((stage::epoch.load()<<8)!=(*static_cast<unsigned *>(p)&~255u) ||
        !face::chat_active.load() || !face::gestures_enabled.load()) return true;
    live_esp32_status_t s{};
    live_esp32_status(&s);
    return !s.active || !s.webrtc_connected || s.standby || s.muted || s.photo_busy || s.tool_busy;
  };
  if (stop(&id)) return;
  tracking::Pause pause;
  char result[256]{};
  perform(nullptr,"internal_story","{}",result,sizeof(result),stop,&id,false,(id&255)-1);
  ESP_LOGI(TAG,"Story gesture: %s",result);
}
#endif
void tracking::listen_nod(unsigned id) {
  auto stop = [](void *p) {
    if (face::nod_ticket.generation.load() != *static_cast<unsigned *>(p) ||
        !face::chat_active.load() || !face::gestures_enabled.load()) return true;
    live_esp32_status_t s{};
    live_esp32_status(&s);
    return !s.active || !s.webrtc_connected || s.standby || s.muted ||
           s.tool_busy || s.photo_busy;
  };
  if (stop(&id)) return;
  char result[256]{};
  tracking::Pause pause;
  perform(nullptr, "listen_nod", "{}", result, sizeof(result), stop, &id, true);
  ESP_LOGI(TAG, "Listening nod: %s", result);
}
#endif
esp_err_t tracking::move(Offset step, bool (*cancelled)(void *), void *context) {
  char result[256]{};
  const auto status = perform(&step, "local_follow", "{}", result, sizeof(result),
                              cancelled, context);
#ifdef STACKCHAN_HYBRID
  auto reason = FollowResult::Fault;
  if (status == ESP_OK) {
    ++follow_steps;
    reason = FollowResult::Settled;
  } else if (status == ESP_ERR_NOT_SUPPORTED) {
    reason = FollowResult::Boundary;
  } else if (!strcmp(result, "controller_busy")) {
    reason = FollowResult::Busy;
  } else if (strstr(result, "startup envelope")) {
    reason = FollowResult::UnsafePose;
  } else if (strstr(result, "cancelled") || strstr(result, "actions_disabled")) {
    reason = FollowResult::Interrupted;
  }
  follow_result = reason;
  follow_last_ms = uint32_t(esp_timer_get_time() / 1000);
  ++follow_attempts;
#endif
  return status;
}
#endif

namespace {
struct Diagnostic {
  const char *name;
  char args[96];
  uint32_t epoch;
};
void diagnostic_task(void *arg) {
  auto *job = static_cast<Diagnostic *>(arg);
  char result[512];
  auto cancel = [](void *p) {
    return static_cast<Diagnostic *>(p)->epoch != cancel_epoch.load();
  };
  const auto err = execute_tool(nullptr, job->name, job->args, result,
                                sizeof(result), cancel, job);
  ESP_LOGI(TAG, "Diagnostic %s result=%s %s", job->name, esp_err_to_name(err),
           result);
  delete job;
  diagnostic_busy = false;
  vTaskDelete(nullptr);
}
} // namespace
void diagnostic(const char *command) {
  if (!strcmp(command, "stop")) {
    cancel_motion();
    return;
  }
  const char *name = nullptr;
  Pose pose;
  int consumed = 0;
  if (!strcmp(command, "pose"))
    name = "get_head_pose";
  else if (!strcmp(command, "center"))
    name = "center_head";
  else if (sscanf(command, "look %6d %6d%n", &pose.yaw, &pose.pitch,
                  &consumed) == 2 &&
           !command[consumed] && valid(pose))
    name = "look_at";
  if (!name || diagnostic_busy.exchange(true)) {
    ESP_LOGW(TAG, "Invalid/busy head diagnostic");
    return;
  }
  auto *job = new (std::nothrow) Diagnostic{name, {}, cancel_epoch.load()};
  if (!job) {
    diagnostic_busy = false;
    return;
  }
  if (!strcmp(name, "look_at"))
    snprintf(job->args, sizeof(job->args),
             "{\"yaw_degrees\":%d,\"pitch_degrees\":%d}", pose.yaw, pose.pitch);
  else
    snprintf(job->args, sizeof(job->args), "{}");
  if (xTaskCreate(diagnostic_task, "head_test", 4096, job, 2, nullptr) !=
      pdPASS) {
    delete job;
    diagnostic_busy = false;
  }
}
} // namespace stackchan
