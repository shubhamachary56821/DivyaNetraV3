cmake_minimum_required(VERSION 3.16)
project(DivyaNetraV2 VERSION 2.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_subdirectory(app)

include(CTest)
if(BUILD_TESTING)
  add_subdirectory(tests/cpp)
endif()
