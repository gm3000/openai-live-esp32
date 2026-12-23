"""Stage the GPT-Live AI.AGENT entry on the pinned firmware copy."""
from pathlib import Path
import os
import re
import shutil

def replace(name, before, after):
    p = Path(name)
    s = p.read_text()
    if s.count(before) != 1:
        raise RuntimeError(f'Unexpected firmware revision in {name}: {before}')
    p.write_text(s.replace(before, after))

def section(name, start, end, body):
    s = Path(name).read_text()
    i = s.index(start)
    replace(name, s[i:s.index(end, i)], body)

entry = 'main/main.cpp'
section(entry, '    const bool skip_mooncake', '        // Install apps', '    {\n')
section(entry, '        hal_toggles::register_app_id(hal_toggles::App::Avatar', '        // Main loop', '')
section(entry, '    // Start xiaozhi', '\n}', '    extern void gpt_live_run();\n    gpt_live_run();')
replace('main/apps/app_ai_agent/app_ai_agent.cpp', '"AI.AGENT"', '"GPT-LIVE"')
launcher = 'main/apps/app_launcher/app_launcher.cpp'
section(launcher, '    if (!_startup_checked', '\n}', '    create_launcher_view();')
section(launcher, '    if (_startup_worker)', '\n}', '    _view->update();')
section(launcher, '    hal_toggles::ToggleStates', '    _view->onAppClicked', '    auto apps = getAppProps();\n    _view->init(apps, -1);\n')
hal = 'main/hal/hal.cpp'
section(hal, '    esp_err_t ret = nvs_flash_init()', '    lvgl_init();',
        '    ESP_ERROR_CHECK(nvs_flash_init());\n    xiaozhi_board_init();\n    io_expander_init();\n')
section(hal, '    mclog::tagInfo(_tag, "start factory reset"', '\n}', '    return;')
board = 'main/hal/board/stackchan.cc'
replace(board, 'StackChanCamera* camera_;', 'StackChanCamera* camera_ = nullptr;')
replace(board, '        InitializeCamera();', '')
audio = 'xiaozhi-esp32/main/'
replace(audio+'audio/audio_codec.h', '    virtual void Start();', '''    virtual void Start();
    // CoreS3 applies output_volume_ while opening the amp. Avoid the persistent
    // SetOutputVolume path, including the HAL's write-and-restore option.
    void EnableLiveOutput(int level) {
        const int saved = output_volume_;
        output_volume_ = level;
        EnableOutput(true);
        output_volume_ = saved;
    }
    virtual bool SetLiveVolume(int) { return false; }
    int ReadPCM(int16_t* p, int n) { return Read(p,n); }
    int WritePCM(const int16_t* p, int n) { return Write(p,n); }''')
replace(audio+'boards/m5stack/core-s3/cores3_audio_codec.cc',
        'ESP_ERROR_CHECK_WITHOUT_ABORT(esp_codec_dev_read(input_dev_, (void*)dest, samples * sizeof(int16_t)));',
        'if (esp_codec_dev_read(input_dev_, dest, samples * sizeof(int16_t)) != ESP_OK) return 0;')
codec = audio+'boards/m5stack/core-s3/cores3_audio_codec.cc'
replace(Path(codec).with_suffix('.h'), '    virtual void SetOutputVolume(int volume) override;', '''
    virtual void SetOutputVolume(int volume) override;
    bool SetLiveVolume(int level) override {
        return output_enabled_ && level >= 0 && level <= 100 &&
               esp_codec_dev_set_out_vol(output_dev_, level) == ESP_CODEC_DEV_OK;
    }''')
import runpy
runpy.run_path(str(Path(__file__).with_name('probe_codec.py')))['patch'](Path.cwd())
replace(codec, '#define TAG "CoreS3AudioCodec"', '''#define TAG "CoreS3AudioCodec"
#include "esp_attr.h"
// One writer (I2S TX ISR). No locks, allocation, logging or PSRAM from the ISR.
static DRAM_ATTR uint32_t missed_tx;
static bool IRAM_ATTR tx_queue_full(i2s_chan_handle_t, i2s_event_data_t*, void*) {
    uint32_t n = __atomic_load_n(&missed_tx, __ATOMIC_RELAXED);
    __atomic_store_n(&missed_tx, n + 1, __ATOMIC_RELAXED);
    return false;
}
uint32_t alpha_tx_starvations() {
    return __atomic_load_n(&missed_tx, __ATOMIC_RELAXED);
}''')
replace(codec, '    ESP_ERROR_CHECK(i2s_channel_enable(tx_handle_));',
        '''    i2s_event_callbacks_t events{};
    events.on_send_q_ovf = tx_queue_full;
    ESP_ERROR_CHECK(i2s_channel_register_event_callback(tx_handle_, &events, nullptr));
    ESP_ERROR_CHECK(i2s_channel_enable(tx_handle_));''')

# Set both new builds and incremental builds, where sdkconfig overrides defaults.
wifi = {'ESP_WIFI_STATIC_RX_BUFFER_NUM': 6, 'ESP_WIFI_DYNAMIC_RX_BUFFER_NUM': 12,
        'ESP_WIFI_RX_BA_WIN': 6}
for path in (Path('sdkconfig.defaults'), Path('sdkconfig')):
    if not path.exists():
        continue
    text = path.read_text()
    for key, value in wifi.items():
        text, count = re.subn(rf'^CONFIG_{key}=\d+$', f'CONFIG_{key}={value}', text, flags=re.M)
        if count != 1:
            raise RuntimeError(f'Check {key} in {path}')
    if text != path.read_text():
        path.write_text(text)
with open('sdkconfig.defaults.local','a') as f:
    f.write('CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=n\nCONFIG_LIVE_ESP32_PLAYBACK_CORE_1=y\nCONFIG_LWIP_UDP_RECVMBOX_SIZE=16\n')
# IDF creates the live target after configuring main. Apply its public
# definition at the end of the generated project's top-level CMakeLists.
with Path('CMakeLists.txt').open('a') as project:
    project.write('''
idf_component_get_property(alpha_live_lib live COMPONENT_LIB)
target_compile_definitions(${alpha_live_lib} PUBLIC LIVE_MAX_FUNCTION_TOOLS=11)
''')
p = Path('main/CMakeLists.txt')
p.write_text(p.read_text().split('target_link_options(${COMPONENT_LIB} INTERFACE\n    -Wl,-u,live_esp32_init')[0]+'''
set(root "$ENV{LIVE_SDK_ROOT}")
target_include_directories(${COMPONENT_LIB} PRIVATE
    "$ENV{ALPHA_PRIVATE_DIR}" "${root}/examples/common" "${root}/protocol"
    "${root}/examples/stackchan_hybrid/main")
target_sources(${COMPONENT_LIB} PRIVATE
    "${root}/examples/common/StandaloneWifi.cpp"
    "${root}/protocol/lan.cpp"
    "${root}/tools/stackchan_alpha/voice.cpp")
target_compile_definitions(${COMPONENT_LIB} PRIVATE STACKCHAN_PSA_LAN=1)
target_link_options(${COMPONENT_LIB} INTERFACE -Wl,--wrap=nvs_flash_erase -Wl,--wrap=nvs_flash_erase_partition)
''')
# Also remove fallback and manual calibration persistence from the staged TU.
servo = Path('main/hal/hal_servo.cpp')
write = 'settings.SetInt(_config.settingZeroPositionKey, _zero_pos);'
source = servo.read_text()
if source.count(write) != 3:
    raise RuntimeError('Review servo calibration paths')
servo.write_text(source.replace(write, '(void)settings;').replace(
    'Settings settings(_config.settingNs, true);', 'Settings settings(_config.settingNs, false);'))

# Factory layout has no assets or OTA slots. Only bundle the launcher's images.
replace(hal, '    esp_ota_img_states_t ota_state;',
        '    if (running->subtype == ESP_PARTITION_SUBTYPE_APP_FACTORY) return;\n    esp_ota_img_states_t ota_state;')
icons = ('icon_ai_agent', 'icon_indicator_left', 'icon_indicator_right')
lookup = ''
with p.open('a') as f:
    f.write('''target_sources(${COMPONENT_LIB} PRIVATE "$ENV{HOME}/.local/share/stackchan-v01/font/stackchan_zh.c")
include("$ENV{LIVE_SDK_ROOT}/tools/stackchan_alpha/app_fonts.cmake")
''')
    for name in icons:
        f.write(f'target_add_binary_data(${{COMPONENT_LIB}} "assets/assets_bin/{name}.bin" BINARY)\n')
        lookup += f'''    if (name == "{name}.bin") {{
        extern const uint8_t {name}_begin[] asm("_binary_{name}_bin_start");
        extern const uint8_t {name}_end[] asm("_binary_{name}_bin_end");
        data_ptr = const_cast<uint8_t*>({name}_begin);
        data_size = {name}_end - {name}_begin;
    }} else '''
section('main/assets/assets.cpp', '    // Attempt to access singleton',
        '        mclog::tagError', lookup + '{\n')

import json
schema = Path(os.environ['LIVE_SDK_ROOT']) / 'server/alpha_motion.json'
extra = json.loads(schema.with_name('alpha_agent.json').read_text())
device = json.loads(schema.read_text()) + [extra['timer'], extra['view'], extra['volume']]
# The broker supplies the full expression description after validating this profile.
del next(tool for tool in device if tool['name']=='set_expression')['description']
import sys
sys.path.insert(0,str(schema.parent))
import behaviors
behaviors.declare(device)
import stage
stage.declare(device)
tools = json.dumps(device, separators=(',', ':'))
if len(device)+1 != 11 or len(json.dumps([extra['photo'], *device], separators=(',', ':'))) > 4096:
    raise RuntimeError('SDK client tools exceed wire budget')
Path('main/alpha_face.hpp').write_text('constexpr char face_tools[] = R"tools(' + tools + ')tools";\n')

# The worker exclusively owns one on-demand camera. No boot-time preview.
replace(board, '    void InitializeCamera()', 'public:\n    StackChanCamera* OpenVisionCamera()')
replace(board, '''        camera_ = new StackChanCamera(video_config);
        camera_->SetHMirror(false);''', '''        auto *device = new (std::nothrow) StackChanCamera(video_config);
        if (device) device->SetHMirror(false);
        return device;''')
with open(board, 'a') as f:
    f.write('''
StackChanCamera* alpha_open_camera() {
    return static_cast<M5StackCoreS3Board&>(Board::GetInstance()).OpenVisionCamera();
}
''')
replace('main/hal/board/stackchan_camera.h', '    bool StreamCaptures();',
        '''    bool StreamCaptures();
    bool ReadVisionFrame() { return CaptureFrame(false, 1); }
    bool ReadGrayFrame(uint8_t *gray, size_t capacity) {
        return gray && CaptureFrame(false, 1, gray, capacity);
    }''')
video = audio+'boards/common/esp_video'
shutil.copyfile(Path(__file__).with_name('GrayPixels.hpp'), Path(video).with_name('GrayPixels.hpp'))
replace(video+'.h', 'bool CaptureFrame(bool preview, int discard_frames);',
        'bool CaptureFrame(bool preview, int discard_frames, uint8_t *gray=nullptr, size_t capacity=0);')
replace(video+'.cc', '#include "esp_video.h"', '#include "esp_video.h"\n#include "GrayPixels.hpp"')
replace(video+'.cc', 'bool EspVideo::CaptureFrame(bool preview, int discard_frames) {',
        'bool EspVideo::CaptureFrame(bool preview, int discard_frames, uint8_t *gray, size_t capacity) {')
replace(video+'.cc', '        if (i == discard_frames) {',
        '''        if (i == discard_frames && gray) {
            bool ok = false;
            if (buf.index < mmap_buffers_.size() &&
                (sensor_format_ == V4L2_PIX_FMT_YUYV || sensor_format_ == V4L2_PIX_FMT_UYVY)) {
                const auto &mapped = mmap_buffers_[buf.index];
                ok = alpha_vision::copy_luma(mapped.start, mapped.length, buf.bytesused,
                    frame_.width, frame_.height, sensor_format_ == V4L2_PIX_FMT_UYVY, gray, capacity);
            }
            // Requeue on both success and failure, before starting software JPEG.
            return ioctl(video_fd_, VIDIOC_QBUF, &buf) == 0 && ok;
        }
        if (i == discard_frames) {''')
with p.open('a') as f:
    f.write('''
target_sources(${COMPONENT_LIB} PRIVATE "${root}/tools/stackchan_alpha/vision.cpp")
target_include_directories(${COMPONENT_LIB} PRIVATE "${root}/examples/m5stack/main")
''')
with p.open('a') as f:
    f.write('''
set(alpha_src "${root}/tools/stackchan_alpha")
set(motor_src "${root}/examples/stackchan/main")
target_include_directories(${COMPONENT_LIB} PRIVATE "${alpha_src}")
target_sources(${COMPONENT_LIB} PRIVATE "${motor_src}/Motion.cpp" "${motor_src}/Lights.cpp")
set_source_files_properties("${alpha_src}/voice.cpp" "${alpha_src}/vision.cpp"
    "${motor_src}/Motion.cpp" "${motor_src}/Lights.cpp"
    PROPERTIES COMPILE_DEFINITIONS "STACKCHAN_FACE;STACKCHAN_HYBRID;STACKCHAN_ALPHA")
''')
