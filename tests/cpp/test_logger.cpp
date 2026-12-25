#include <gtest/gtest.h>

#include <fstream>
#include <iterator>

#include "divyanetra/logger.hpp"
#include "temp_dir.hpp"

namespace fs = std::filesystem;

static std::string slurp(const fs::path& p) {
    std::ifstream in(p);
    return {std::istreambuf_iterator<char>(in), {}};
}

TEST(Logger, WritesOneLinePerEvent) {
    TempDir dir;
    const auto file = dir.path / "logs" / "a.log";
    dn::Logger log(file, 1024, 1, dn::LogLevel::Critical);
    log.debug("first\nsecond");
    const std::string text = slurp(file);
    EXPECT_NE(text.find("DEBUG    | first second"), std::string::npos);
}

TEST(Logger, RotatesAndKeepsOnlyTheBackupsAsked) {
    TempDir dir;
    const auto file = dir.path / "a.log";
    dn::Logger log(file, 100, 2, dn::LogLevel::Critical);
    for (int i = 0; i < 20; ++i) log.info("message " + std::to_string(i));
    EXPECT_TRUE(fs::exists(dir.path / "a.log.1"));
    EXPECT_TRUE(fs::exists(dir.path / "a.log.2"));
    EXPECT_FALSE(fs::exists(dir.path / "a.log.3"));
    EXPECT_NE(slurp(file).find("message 19"), std::string::npos);
}

TEST(Logger, RejectsUnusablePathAndUnknownLevel) {
    TempDir dir;
    EXPECT_THROW(dn::Logger(dir.path, 100, 1), std::exception);
    EXPECT_THROW(dn::parse_log_level("LOUD"), std::invalid_argument);
}
