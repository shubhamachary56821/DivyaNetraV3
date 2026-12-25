find_package(nlohmann_json 3.10 REQUIRED)
find_package(Threads REQUIRED)

add_library(dn_core
  src/logger.cpp
  src/config.cpp
  src/environment.cpp
)
target_include_directories(dn_core PUBLIC include)
target_link_libraries(dn_core
  PUBLIC nlohmann_json::nlohmann_json Threads::Threads)
target_compile_options(dn_core PRIVATE -Wall -Wextra -Wpedantic)

add_executable(divyanetra src/main.cpp)
target_link_libraries(divyanetra PRIVATE dn_core)
target_compile_options(divyanetra PRIVATE -Wall -Wextra -Wpedantic)
target_compile_definitions(divyanetra
  PRIVATE DN_PROJECT_DIR="${PROJECT_SOURCE_DIR}")
