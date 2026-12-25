#include <gtest/gtest.h>

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>
#include <sys/wait.h>

#include "divyanetra/alerts.hpp"
#include "divyanetra/config.hpp"
#include "divyanetra/event_store.hpp"
#include "divyanetra/report.hpp"
#include "temp_dir.hpp"

namespace fs = std::filesystem;

namespace {

fs::path write_file(const TempDir& dir, const std::string& name,
                    const std::string& text) {
    const auto p = dir.path / name;
    std::ofstream out(p);
    out << text;
    return p;
}

int run_divyanetra_with_args(const std::string& args) {
#ifdef DN_APP_BIN
    const std::string cmd = "\"" + std::string(DN_APP_BIN) + "\" " + args +
                            " >/dev/null 2>&1";
    const int rc = std::system(cmd.c_str());
    if (rc == -1) return -1;
    return WIFEXITED(rc) ? WEXITSTATUS(rc) : -1;
#else
    (void)args;
    return -1;
#endif
}

}  // namespace

TEST(EdgeCases, LaptopOverrideLoadsAndRejectsMalformedJson) {
    const fs::path base = fs::path(DN_SOURCE_DIR) / "config" / "settings.json";
    const fs::path laptop =
        fs::path(DN_SOURCE_DIR) / "config" / "settings.laptop.json";

    const auto cfg = dn::Config::load(base, laptop);
    EXPECT_EQ(cfg.get<int>("cameras.camera_a.device_index", -1), 0);
    EXPECT_EQ(cfg.get<int>("cameras.camera_b.device_index", -1), 0);

    TempDir dir;
    const auto bad = write_file(dir, "bad.json", "{not valid json");
    EXPECT_THROW(dn::Config::load(base, bad), dn::ConfigError);
}

TEST(EdgeCases, ReportEmptyDbAndTimeWindowFiltering) {
    TempDir dir;
    dn::EventStore store(dir.path / "events.db");

    const auto empty_summary = dn::build_report_summary(store);
    EXPECT_EQ(empty_summary.event_count, 0u);
    EXPECT_EQ(empty_summary.session_count, 0u);

    store.start_session("s-win", "MONITORING");
    store.record_event("s-win", "HIGH", "FireModule", "SMOKE_ALERT", "{}");

    const auto future_only = dn::build_report_summary(
        store, 4102444800000LL, 4102531200000LL);
    EXPECT_EQ(future_only.event_count, 0u);
}

TEST(EdgeCases, AlertsEscapesSpecialCharsAndRejectsMissingRepo) {
    dn::GitHubConfig bad_cfg;
    bad_cfg.owner = "";
    bad_cfg.repo = "DivyaNetraV2";
    bad_cfg.dry_run = true;

    dn::GitHubIssueAdapter bad_adapter(bad_cfg);
    dn::AlertMessage msg{
        "Line1 \"quoted\" \\ slash", "MEDIUM", "Sensors", "TEMP_WARN",
        "Line A\nLine B", R"({"temp":42})"};

    const auto err = bad_adapter.create_issue(msg);
    EXPECT_FALSE(err.ok);

    dn::GitHubConfig ok_cfg = bad_cfg;
    ok_cfg.owner = "shubhamachary56821";
    dn::GitHubIssueAdapter ok_adapter(ok_cfg);
    const auto payload = ok_adapter.build_payload(msg);
    const auto dumped = payload.dump();
    EXPECT_NE(dumped.find("Line A\\nLine B"), std::string::npos);
}

TEST(EdgeCases, CliMissingConfigReturnsConfigErrorExitCode) {
    const int rc = run_divyanetra_with_args("--config /nonexistent/settings.json");
    EXPECT_EQ(rc, 5);
}
