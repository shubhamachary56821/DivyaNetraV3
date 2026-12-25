#pragma once

#include <cstdint>
#include <filesystem>
#include <map>
#include <string>

#include <nlohmann/json.hpp>

#include "divyanetra/event_store.hpp"

namespace dn {

struct ReportSummary {
    std::int64_t window_start_epoch_ms = 0;
    std::int64_t window_end_epoch_ms = 0;
    std::size_t session_count = 0;
    std::size_t event_count = 0;
    std::map<std::string, std::size_t> by_severity;
    std::map<std::string, std::size_t> by_source;
    std::map<std::string, std::size_t> by_event_type;
};

// Aggregates stored events into a weekly/window summary.
// If window_start_epoch_ms == 0 and window_end_epoch_ms == 0, all events are included.
ReportSummary build_report_summary(const EventStore& store,
                                   std::int64_t window_start_epoch_ms = 0,
                                   std::int64_t window_end_epoch_ms = 0,
                                   std::size_t max_events = 10000);

nlohmann::json to_json(const ReportSummary& summary);
std::string format_weekly_report(const ReportSummary& summary);
void write_json_report(const ReportSummary& summary,
                       const std::filesystem::path& output_path);

}  // namespace dn
