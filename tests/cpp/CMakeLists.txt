find_package(GTest REQUIRED)
include(GoogleTest)

add_executable(dn_tests
  test_logger.cpp
  test_config.cpp
  test_environment.cpp
)
target_link_libraries(dn_tests PRIVATE dn_core GTest::gtest_main)
target_compile_definitions(dn_tests
  PRIVATE DN_SOURCE_DIR="${PROJECT_SOURCE_DIR}")
gtest_discover_tests(dn_tests)

add_test(NAME App.Help COMMAND divyanetra --help)
add_test(NAME App.RejectsUnknownOption COMMAND divyanetra --bogus)
set_tests_properties(App.RejectsUnknownOption PROPERTIES WILL_FAIL TRUE)
