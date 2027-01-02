# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.22)
project(PDesktop LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
find_package(Qt6 6.8 REQUIRED COMPONENTS Widgets WebEngineWidgets DBus Network Svg)
qt_standard_project_setup()
add_library(navigation STATIC src/navigation.cpp src/navigation.h)
target_link_libraries(navigation PUBLIC Qt6::Core)
target_include_directories(navigation PUBLIC src)
qt_add_executable(pdesktop src/main.cpp src/tray.cpp src/tray.h src/activation.cpp src/activation.h src/notifications.cpp src/notifications.h)
qt_add_resources(pdesktop "service_icons" PREFIX "/" FILES
  assets/io.github.izbhle.pdesktop.Dev.svg
  assets/io.github.izbhle.pdesktop.Dev.mail.svg
  assets/io.github.izbhle.pdesktop.Dev.calendar.svg
  assets/io.github.izbhle.pdesktop.Dev.lumo.svg)
target_link_libraries(pdesktop PRIVATE navigation Qt6::Widgets Qt6::WebEngineWidgets Qt6::DBus Qt6::Network)
install(TARGETS pdesktop RUNTIME DESTINATION bin)
install(FILES packaging/io.github.izbhle.pdesktop.Dev.desktop DESTINATION share/applications)
install(FILES packaging/io.github.izbhle.pdesktop.Dev.metainfo.xml DESTINATION share/metainfo)
# Rasterize original local SVG sources inside the SDK. Host-side Flatpak
# export validation needs only its ordinary PNG decoder, not an SVG loader.
qt_add_executable(render_notification_icon tools/render-notification-icon.cpp)
target_link_libraries(render_notification_icon PRIVATE Qt6::Core Qt6::Gui Qt6::Svg)
set(notification_icons)
foreach(service mail calendar lumo)
  set(icon_name io.github.izbhle.pdesktop.Dev.${service})
  set(icon_png "${CMAKE_CURRENT_BINARY_DIR}/${icon_name}.png")
  add_custom_command(OUTPUT "${icon_png}"
    COMMAND render_notification_icon "${CMAKE_CURRENT_SOURCE_DIR}/assets/${icon_name}.svg" "${icon_png}"
    DEPENDS render_notification_icon "${CMAKE_CURRENT_SOURCE_DIR}/assets/${icon_name}.svg"
    VERBATIM)
  list(APPEND notification_icons "${icon_png}")
endforeach()
set(app_icon "${CMAKE_CURRENT_BINARY_DIR}/io.github.izbhle.pdesktop.Dev.png")
add_custom_command(OUTPUT "${app_icon}"
  COMMAND render_notification_icon "${CMAKE_CURRENT_SOURCE_DIR}/assets/io.github.izbhle.pdesktop.Dev.svg" "${app_icon}"
  DEPENDS render_notification_icon "${CMAKE_CURRENT_SOURCE_DIR}/assets/io.github.izbhle.pdesktop.Dev.svg" VERBATIM)
list(APPEND notification_icons "${app_icon}")
add_custom_target(notification_icons ALL DEPENDS ${notification_icons})
install(FILES ${notification_icons} DESTINATION share/icons/hicolor/128x128/apps)
install(FILES LICENSE NOTICE.md DESTINATION share/doc/pdesktop)
include(CTest)
if(BUILD_TESTING)
  find_package(Qt6 REQUIRED COMPONENTS Test)
  qt_add_executable(navigation_test tests/navigation_test.cpp)
  target_link_libraries(navigation_test PRIVATE navigation Qt6::Test)
  add_test(NAME navigation COMMAND navigation_test)
endif()
