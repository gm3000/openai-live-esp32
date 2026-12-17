set(sc "../../stackchan/main")
set(m5 "../../m5stack/main")
set(core "../../../components/live_esp32/include")
idf_component_register(SRCS "main.cpp" "CameraBench.cpp" "Broker.cpp" "../../stackchan_terminal/main/RemoteVision.cpp" "${sc}/Tracking.cpp" "${m5}/Camera.cpp" "../../../protocol/lan.cpp"
    "${sc}/Lights.cpp" "${sc}/Motion.cpp" "${sc}/AppSupport.cpp" "${sc}/Battery.cpp" "${sc}/FaceView.cpp"
    "${m5}/Audio.cpp" "${m5}/View.cpp" "../../common/StandaloneWifi.cpp"
    "../../common/fonts/live_font_16.c" "../../common/fonts/live_font_18.c"
    "../../common/fonts/live_font_22.c"
    INCLUDE_DIRS "." "../../stackchan_terminal/main" "${sc}" "${m5}" "../../common" "../../common/fonts" "${core}" "../../../protocol"
    PRIV_INCLUDE_DIRS "$ENV{LIVE_VOICE_PRIVATE_DIR}"
    REQUIRES esp_new_jpeg esp_video live_esp32 m5stack_core_s3 esp_wifi esp_event esp_netif nvs_flash esp_driver_usb_serial_jtag
        esp_timer esp_driver_uart mbedtls json esp_app_format)
target_compile_definitions(${COMPONENT_LIB} PRIVATE STACKCHAN_FACE=1 STACKCHAN_TERMINAL=1 STACKCHAN_HYBRID=1)
if(DEFINED ENV{STACKCHAN_ZH_FONT})
    target_sources(${COMPONENT_LIB} PRIVATE "$ENV{STACKCHAN_ZH_FONT}")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE STACKCHAN_ZH_CAPTIONS=1)
endif()
