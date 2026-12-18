cmake_minimum_required(VERSION 3.24)
# This project is staged outside the firmware and uses its own component lock.
set(sdk "$ENV{LIVE_SDK_ROOT}")
set(EXTRA_COMPONENT_DIRS
    "$ENV{LIVE_PEER_DEPS_DIR}/mbedtls"
    "${sdk}/components/live" "${sdk}/components/live_peer")
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(stackchan_link_probe)
