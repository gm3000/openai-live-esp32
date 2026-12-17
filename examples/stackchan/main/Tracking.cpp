#include "Tracking.hpp"
#ifdef STACKCHAN_HYBRID
#include "HybridPolicy.hpp"
#include "ViewConsent.hpp"
#endif
#include "ExpressionTool.hpp"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#ifdef STACKCHAN_TERMINAL
#include "RemoteVision.hpp"
#else
#include "human_face_detect.hpp"
#endif
#include "live_esp32.h"

namespace stackchan::tracking {
namespace {
constexpr char TAG[] = "FaceTrack";
Filter filter;
AudioPacing pacing;
std::atomic<uint32_t> skipped{0};
std::atomic<uint32_t> hold_until{0};
uint32_t stream_epoch, last_step, last_report;
std::atomic<uint32_t> frames{0}, hits{0}, moves{0}, last_seen{0};
uint32_t ms() { return uint32_t(esp_timer_get_time() / 1000); }

bool running() {
  if (!enabled || pauses || epoch.load() != stream_epoch)
    return false;
  live_esp32_status_t s{};
  live_esp32_status(&s);
#ifdef STACKCHAN_TERMINAL
#ifdef STACKCHAN_HYBRID
  if (hybrid::local_camera) return !s.busy && !s.photo_busy && !s.tool_busy;
#endif
  if (!s.active || !s.webrtc_connected || s.standby) return false;
#endif
  return !s.photo_busy && !s.tool_busy && !s.muted && (!s.busy || s.active);
}
bool cancelled(void *) {
#ifdef STACKCHAN_HYBRID
  if (hybrid::local_camera || !face::chat_active) return true;
#endif
  return !face::gestures_enabled.load() || !running();
}
void clear() {
  locked = false;
  gaze = 0;
}
#ifdef STACKCHAN_TERMINAL
#ifdef STACKCHAN_HYBRID
hybrid::VisionRecovery recovery;
hybrid::LocalPacing local_pacing;
#else
unsigned timeouts;
#endif
#else
ModelCache<HumanFaceDetect> cache;
#endif
bool pressure;
Memory memory() {
  return {heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
          heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
          heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA)};
}
void report_memory(const char *phase, Memory m) {
  ESP_LOGI(TAG, "%s internal=%u dma_largest=%u psram=%u", phase,
           unsigned(m.internal), unsigned(m.dma_block), unsigned(m.psram));
}
bool stream_running() {
  return !pressure && !face::nod_ticket.queued.load() && running();
}
void consume(uint8_t *data) {
  live_esp32_status_t audio{};
  live_esp32_status(&audio);
  if (audio.active && memory().critical()) {
    pressure = true;
    return;
  }
  unsigned minimum_ms = 0;
#ifdef STACKCHAN_HYBRID
  if (recovery.waiting(ms())) return;
  const auto load = hybrid::voice_load.load();
  const bool recovery_frame = load == hybrid::Load::Recovering;
  if (recovery_frame) {
    if (locked.load()) clear();
    minimum_ms = hybrid::recovery_interval(face::chat_active && enabled, ms(),
        hybrid::view.user_at.load(), hybrid::receiving_audio.load());
    if (!minimum_ms) return;
  } else {
    minimum_ms = hybrid::weak_link ? 500 :
        hybrid::local_camera ? local_pacing.interval : hybrid::interval_ms(load);
  }
#endif
  bool paced = audio.active;
#ifdef STACKCHAN_HYBRID
  paced |= hybrid::local_camera.load();
#endif
  if (!pacing.sample(ms(), paced, audio.playout_rebuffers, minimum_ms)) {
    ++skipped;
    return;
  }
  int x = -1, y = -1;
  const uint32_t began = ms();
#ifdef STACKCHAN_TERMINAL
  unsigned count = 0;
  const bool ok = vision::detect(data, running, stream_epoch, x, y, count);
  const auto now = ms();
  if (!running()) return;
#ifdef STACKCHAN_HYBRID
  if (hybrid::local_camera) local_pacing.record(ok, now - began);
#endif
  if (!ok || now - began >= 500) {
    x = y = -1;
#ifdef STACKCHAN_HYBRID
    clear();
    filter = {};
    ++hybrid::vision_misses;
    const bool retry = recovery.retry(now);
    waiting = recovery.misses >= 4;
    if (recovery.misses % 4 == 0)
      ESP_LOGW(TAG, "Vision misses=%u elapsed_ms=%u retry=%d", recovery.misses,
               unsigned(now - began), retry);
    if (!retry) {
#else
    if (++timeouts >= 4) {
#endif
      enable(false);
      failed = true;
      ESP_LOGW(TAG, "Mac detection unavailable, tracking disabled");
      return;
    }
  } else {
#ifdef STACKCHAN_HYBRID
    if (recovery.misses >= 4)
      ESP_LOGI(TAG, "Vision recovered after %u misses", recovery.misses);
    recovery = {};
    waiting = false;
#else
    timeouts = 0;
#endif
  }
#else
  // This memory belongs to the dequeued V4L2 buffer, only until we return.
  dl::image::img_t img{data, 320, 240, dl::image::DL_IMAGE_PIX_TYPE_RGB565BE};
  const auto &faces = cache.model->run(img);
  const auto now = ms();
  if (!running())
    return;
  const unsigned count = faces.size();
  if (faces.size() == 1 && now - began < 600) {
    const auto &f = faces.front();
    const auto &b = f.box;
    if (f.score >= 0.72f && b.size() >= 4 && b[2] - b[0] >= 30 &&
        b[3] - b[1] >= 30) {
      x = (b[0] + b[2]) / 2;
      y = (b[1] + b[3]) / 2;
    }
  }
#endif
  ++frames;
#ifdef STACKCHAN_HYBRID
  if (recovery_frame || hybrid::voice_load == hybrid::Load::Recovering) {
    clear();
    filter = {};
    return;
  }
#endif
  auto target = filter.update(now, x, y, x >= 0);
  if (target.found) {
    ++hits;
    gaze = unsigned(target.eyes.x + 32) | (unsigned(target.eyes.y + 32) << 8);
    last_seen = now;
  } else {
    gaze = 0;
  }
  const bool changed = locked.exchange(target.found) != target.found;
  if (changed || now - last_report >= 5000) {
    ESP_LOGI(TAG, "locked=%d count=%u infer_ms=%u eyes=%d,%d stack_min=%u",
             target.found, count, unsigned(now - began),
             target.eyes.x, target.eyes.y, unsigned(uxTaskGetStackHighWaterMark(nullptr)));
    last_report = now;
  }
  const auto hold = hold_until.load();
  if (hold && int32_t(now - hold) >= 0) {
    auto expected = hold;
    hold_until.compare_exchange_strong(expected, 0);
  }
  if (target.step.moving() && !hold_until && now - last_step >= 2000 &&
      !cancelled(nullptr)) {
    last_step = now;
    const auto result = move(target.step, cancelled, nullptr);
    filter = {};
    if (result == ESP_OK)
      ++moves;
    else if (result == ESP_FAIL) {
      ESP_LOGE(TAG, "Motion fault, stopping tracking");
      enable(false);
    }
    ESP_LOGI(TAG, "step=%d,%d result=%s", target.step.x, target.step.y,
             esp_err_to_name(result));
  }
  vTaskDelay(pdMS_TO_TICKS(15));
}

void task(void *) {
  available = true;
  status();
  unsigned failures = 0, waits = 0;
  uint32_t previous_epoch = 0;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(150));
#ifdef STACKCHAN_HYBRID
    if (const auto id = face::nod_ticket.take(ms())) {
      if (!hybrid::speaking && hybrid::voice_load == hybrid::Load::Normal)
        listen_nod(id);
    }
#endif
    stream_epoch = epoch.load();
#ifndef STACKCHAN_TERMINAL
    if (cache.expire(ms(), enabled.load()))
      report_memory("Model released", memory());
#endif
    if (!running())
      continue;
    if (previous_epoch != stream_epoch) {
      waits = failures = 0;
      previous_epoch = stream_epoch;
    }
    auto ram = memory();
#ifdef STACKCHAN_TERMINAL
#ifdef STACKCHAN_HYBRID
    recovery = {};
    local_pacing = {};
#else
    timeouts = 0;
#endif
    if (!ram.can_stream()) {
      waiting = true;
      report_memory("Camera waiting", ram);
#else
    if (!cache.model && ram.can_load(heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM))) {
      waiting = true;
      report_memory("Loading model", ram);
      // Finish both detection stages before allocating camera DMA buffers.
      cache.model.emplace(
          static_cast<HumanFaceDetect::model_type_t>(CONFIG_DEFAULT_HUMAN_FACE_DETECT_MODEL),
          false);
      ram = memory();
      report_memory("Model loaded", ram);
      if (!running())
        continue;
    }
    if (!cache.model || !ram.can_stream()) {
      waiting = true;
      report_memory(cache.model ? "Camera waiting" : "Model waiting", ram);
#endif
      if (++waits >= 10 && running()) {
        enable(false);
        failed = true;
      }
      vTaskDelay(pdMS_TO_TICKS(850));
      continue;
    }
    waits = 0;
    waiting = false;
    filter = {};
    pacing = {};
    ESP_LOGI(TAG, "Local camera starting");
    pressure = false;
    const auto err = board::track_stream(stream_running, consume);
#ifdef STACKCHAN_HYBRID
    vision::release_encoder();
#endif
    clear();
    ESP_LOGI(TAG, "Local camera released: %s", esp_err_to_name(err));
    if (pressure)
      report_memory("Camera paused for audio", memory());
    if (!running() || (err == ESP_OK && !pressure)) {
      failures = 0;
      continue;
    }
    waiting = true;
    if (++failures >= 3) {
      ESP_LOGW(TAG, "Repeated capture failure or memory pressure, disabling tracking");
      enable(false);
      failed = true;
      failures = 0;
    }
    vTaskDelay(pdMS_TO_TICKS(500));
  }
}
} // namespace

void init() {
  TaskHandle_t handle;
  if (xTaskCreatePinnedToCoreWithCaps(
      task, "face_track", 24 * 1024, nullptr, 1, &handle, 1,
      MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS)
    ESP_LOGE(TAG, "Tracking task unavailable");
}
void yield_head() {
  // Let an explicit command keep its pose while visual gaze remains active.
  hold_until.store(ms() + 8000);
}
void enable(bool on) {
#ifdef STACKCHAN_TERMINAL
#ifdef STACKCHAN_HYBRID
  if (on && !face::chat_active && !hybrid::local_camera) return;
#else
  if (on && !face::chat_active.load()) return;
#endif
#endif
  const bool next = on && available.load();
#ifdef STACKCHAN_HYBRID
  if (!next || hybrid::local_camera) hybrid::view.stop();
  if (!next) hybrid::local_camera = false;
#endif
  if (enabled.exchange(next) == next)
    return;
  ++epoch;
  waiting = false;
  failed = false;
  clear();
  status();
}
Offset eyes() {
  const auto value = gaze.load();
  if (!enabled || !locked || !value || ms() - last_seen.load() > 900)
    return {};
  return {int(value & 255) - 32, int(value >> 8) - 32};
}
void status() {
  ESP_LOGI(TAG, "available=%d enabled=%d locked=%d frames=%u hits=%u moves=%u skipped=%u",
           int(available.load()), int(enabled.load()), int(locked.load()),
           unsigned(frames.load()), unsigned(hits.load()), unsigned(moves.load()),
           unsigned(skipped.load()));
}
} // namespace stackchan::tracking
