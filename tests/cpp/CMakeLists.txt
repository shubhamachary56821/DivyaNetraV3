find_package(GTest REQUIRED)
include(GoogleTest)

add_executable(dn_tests
  test_logger.cpp
  test_config.cpp
  test_environment.cpp
  test_camera.cpp
  test_perception.cpp
  test_event_store.cpp
  test_mode_controller.cpp
  test_report.cpp
  test_alerts.cpp
  test_voice.cpp
  test_edge_cases.cpp
)
target_link_libraries(dn_tests PRIVATE dn_core GTest::gtest_main)
target_compile_definitions(dn_tests
  PRIVATE DN_SOURCE_DIR="${PROJECT_SOURCE_DIR}"
          DN_APP_BIN="$<TARGET_FILE:divyanetra>")
gtest_discover_tests(dn_tests)

add_test(NAME App.Help COMMAND divyanetra --help)
add_test(NAME App.RejectsUnknownOption COMMAND divyanetra --bogus)
set_tests_properties(App.RejectsUnknownOption PROPERTIES WILL_FAIL TRUE)
add_test(NAME App.OverrideAndReportJson
  COMMAND divyanetra --override "${PROJECT_SOURCE_DIR}/config/settings.laptop.json"
                     --db "${CMAKE_CURRENT_BINARY_DIR}/smoke_events.db"
                     --report-json "${CMAKE_CURRENT_BINARY_DIR}/smoke_report.json")
