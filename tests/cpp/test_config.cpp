#include <gtest/gtest.h>

#include <fstream>

#include "divyanetra/config.hpp"
#include "temp_dir.hpp"

namespace fs = std::filesystem;

static const fs::path kBase =
    fs::path(DN_SOURCE_DIR) / "config" / "settings.json";

static fs::path write(const TempDir& dir, const std::string& text) {
    const auto file = dir.path / "override.json";
    std::ofstream(file) << text;
    return file;
}

TEST(Config, LoadsProjectSettings) {
    const auto config = dn::Config::load(kBase);
    EXPECT_EQ(config.get<std::string>("application.default_mode", ""),
              "STANDBY");
    EXPECT_EQ(config.get<int>("no.such.key", 7), 7);
}

TEST(Config, OverrideChangesOnlyWhatItNames) {
    TempDir dir;
    const auto config = dn::Config::load(
        kBase, write(dir, R"({"cameras":{"camera_b":{"device_index":0}}})"));
    EXPECT_EQ(config.get<int>("cameras.camera_b.device_index", -1), 0);
    EXPECT_EQ(config.get<int>("cameras.camera_b.width", -1), 640);
}

TEST(Config, RejectsUnsafeOrInvalidValues) {
    TempDir dir;
    for (const char* bad : {
             R"({"application":{"manual_activation":false}})",
             R"({"cameras":{"camera_a":{"device_index":-1}}})",
             R"({"cameras":{"camera_a":{"fps":500}}})",
             R"({"perception":{"person_detection":{"confidence":2}}})",
             R"({"severity_actions":{"HIGH":null}})",
             "not json"}) {
        EXPECT_THROW(dn::Config::load(kBase, write(dir, bad)),
                     dn::ConfigError)
            << bad;
    }
}

TEST(Config, ReportsMissingFileAndWrongType) {
    EXPECT_THROW(dn::Config::load("/nonexistent.json"), dn::ConfigError);
    const auto config = dn::Config::load(kBase);
    EXPECT_THROW(config.get<int>("application.default_mode", 0),
                 dn::ConfigError);
}
