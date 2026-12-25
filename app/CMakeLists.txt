option(DN_ENABLE_TENSORRT "Enable optional TensorRT backend on Jetson targets" OFF)

find_package(nlohmann_json 3.10 REQUIRED)
find_package(Threads REQUIRED)
find_package(OpenCV 4 REQUIRED COMPONENTS core imgproc videoio)
find_package(SQLite3 REQUIRED)

set(DN_CORE_SOURCES
  src/logger.cpp
  src/config.cpp
  src/environment.cpp
  src/camera.cpp
  src/perception.cpp
  src/event_store.cpp
  src/mode_controller.cpp
  src/report.cpp
  src/alerts.cpp
  src/voice.cpp
  src/tensorrt_backend.cpp
)

set(DN_HAS_TENSORRT_VAL 0)
if(DN_ENABLE_TENSORRT)
  find_path(NVINFER_INCLUDE_DIR NvInferRuntime.h
    PATHS /usr/include/aarch64-linux-gnu /usr/local/cuda/include)
  find_library(NVINFER_LIB nvinfer
    PATHS /usr/lib/aarch64-linux-gnu /usr/local/cuda/lib64)
  if(NVINFER_INCLUDE_DIR AND NVINFER_LIB)
    set(DN_HAS_TENSORRT_VAL 1)
    message(STATUS "DivyaNetra: TensorRT enabled (${NVINFER_LIB})")
  else()
    message(WARNING "DivyaNetra: DN_ENABLE_TENSORRT requested, but NvInferRuntime/nvinfer not found; keeping CPU/OpenCV build")
  endif()
endif()

add_library(dn_core ${DN_CORE_SOURCES})
target_include_directories(dn_core PUBLIC include)
target_compile_definitions(dn_core PUBLIC DN_HAS_TENSORRT=${DN_HAS_TENSORRT_VAL})
if(DN_HAS_TENSORRT_VAL)
  target_include_directories(dn_core PRIVATE ${NVINFER_INCLUDE_DIR})
  target_link_libraries(dn_core PUBLIC ${NVINFER_LIB})
endif()
target_link_libraries(dn_core
  PUBLIC nlohmann_json::nlohmann_json Threads::Threads ${OpenCV_LIBS} SQLite3::SQLite3)
target_compile_options(dn_core PRIVATE -Wall -Wextra -Wpedantic)

add_executable(divyanetra src/main.cpp)
target_link_libraries(divyanetra PRIVATE dn_core)
target_compile_options(divyanetra PRIVATE -Wall -Wextra -Wpedantic)
target_compile_definitions(divyanetra
  PRIVATE DN_PROJECT_DIR="${PROJECT_SOURCE_DIR}")
