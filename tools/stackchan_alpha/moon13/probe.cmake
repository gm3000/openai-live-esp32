# Included only in a disposable copy of the Alpha voice project.
set(probe "$ENV{LIVE_SDK_ROOT}/tools/stackchan_alpha/moon13")
set(generated "${PROJECT_DIR}/moon-generated/panel.c")
target_sources(${COMPONENT_LIB} PRIVATE "${generated}" "${probe}/bridge.cpp")
set_source_files_properties("${generated}" PROPERTIES
    INCLUDE_DIRECTORIES "$ENV{MOON_HOME}/include"
    COMPILE_OPTIONS "-Wno-parentheses;-Wno-unused-function")
set_property(SOURCE "${alpha_src}/voice.cpp" "${alpha_src}/vision.cpp" APPEND PROPERTY COMPILE_DEFINITIONS STACKCHAN_MOON13=1)
set_property(SOURCE "${alpha_src}/voice.cpp" "${alpha_src}/vision.cpp" APPEND PROPERTY COMPILE_OPTIONS "-include" "${probe}/api.hpp")
include("${probe}/../app_fonts.cmake")
