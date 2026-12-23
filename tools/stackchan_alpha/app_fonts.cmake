include_guard(GLOBAL)
set(font_dir "${CMAKE_CURRENT_LIST_DIR}/../../server/mobile/public/fonts")
set(app_fonts "${CMAKE_CURRENT_BINARY_DIR}/apps/sc_happy.c"
              "${CMAKE_CURRENT_BINARY_DIR}/apps/sc_label.c"
              "${CMAKE_CURRENT_BINARY_DIR}/apps/sc_digits.c")
add_custom_command(OUTPUT ${app_fonts}
    COMMAND bash "${CMAKE_CURRENT_LIST_DIR}/app_fonts.sh" "${CMAKE_CURRENT_BINARY_DIR}/apps"
    DEPENDS "${CMAKE_CURRENT_LIST_DIR}/app_fonts.sh" "${font_dir}/happy.ttf" "${font_dir}/digits.ttf"
    VERBATIM)
target_sources(${COMPONENT_LIB} PRIVATE ${app_fonts})
