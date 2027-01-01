# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.20)
project(DriveKioProbe LANGUAGES CXX)
find_package(Qt6 REQUIRED COMPONENTS Widgets)
find_package(KF6KIO REQUIRED)
add_executable(kio-probe kio-probe.cpp)
target_link_libraries(kio-probe PRIVATE Qt6::Widgets KF6::KIOCore KF6::KIOWidgets)
