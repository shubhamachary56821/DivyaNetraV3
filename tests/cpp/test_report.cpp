#include <gtest/gtest.h>

#include <fstream>
#include <iterator>
#include <nlohmann/json.hpp>

#include "divyanetra/report.hpp"
#include "temp_dir.hpp"

namespace fs = std::filesystem;

TEST(Report, AggregatesCountsAndExportsValidJson) {
    TempDir dir;
    dn::EventStore store(dir.path / "events.db");
    store.start_session("ses-a", "MONITORING");
    store.start_session("ses-b", "CUSTOM");

    store.record_event("ses-a", "HIGH", "FireModule", "SMOKE_ALERT", "{}");
    store.record_event("ses-a", "MEDIUM", "Sensors", "TEMP_WARN", "{}");
    store.record_event("ses-b", "LOW", "ModeController", "MODE_CHANGED", "{}");

    const auto summary = dn::build_report_summary(store);
    EXPECT_EQ(summary.session_count, 2u);
    EXPECT_EQ(summary.event_count, 3u);
    EXPECT_EQ(summary.by_severity.at("ERROR"), 1u);
    EXPECT_EQ(summary.by_severity.at("WARNING"), 1u);
    EXPECT_EQ(summary.by_severity.at("INFO"), 1u);

    const fs::path out_file = dir.path / "reports" / "weekly.json";
    dn::write_json_report(summary, out_file);
    ASSERT_TRUE(fs::exists(out_file));

    std::ifstream in(out_file);
    const auto parsed = nlohmann::json::parse(in);
    EXPECT_EQ(parsed.at("event_count").get<std::size_t>(), 3u);
    EXPECT_EQ(parsed.at("session_count").get<std::size_t>(), 2u);

    const std::string text = dn::format_weekly_report(summary);
    EXPECT_NE(text.find("SMOKE_ALERT"), std::string::npos);
}
