cmake_minimum_required(VERSION 3.8)
project(swarm_control)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic -O2)
endif()
set(CMAKE_CXX_STANDARD 17)

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(swarm_interfaces REQUIRED)

add_library(swarm_mlp src/mlp.cpp)
target_include_directories(swarm_mlp PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>)

add_executable(drone_controller src/drone_controller_node.cpp)
target_link_libraries(drone_controller swarm_mlp)
ament_target_dependencies(drone_controller rclcpp swarm_interfaces)

install(TARGETS swarm_mlp drone_controller
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY include/ DESTINATION include)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  set(MODEL_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../../models" CACHE PATH "Exported policy directory")
  ament_add_gtest(test_mlp test/test_mlp.cpp)
  target_link_libraries(test_mlp swarm_mlp)
  target_compile_definitions(test_mlp PRIVATE MODEL_DIR="${MODEL_DIR}")
endif()

ament_package()
