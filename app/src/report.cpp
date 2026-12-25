#include "divyanetra/report.hpp"

#include <algorithm>
#include <fstream>
#include <set>
#include <sstream>
#include <stdexcept>

namespace fs = std::filesystem;

namespace dn {

ReportSummary build_report_summary(const EventStore& store,
                                   std::int64_t window_start_epoch_ms,
                                   std::int64_t window_end_epoch_ms,
                                   std::size_t max_events) {
    ReportSummary summary;
    summary.window_start_epoch_ms = window_start_epoch_ms;
    summary.window_end_epoch_ms = window_end_epoch_ms;

    const bool bounded = !(window_start_epoch_ms == 0 && window_end_epoch_ms == 0);
    const auto rows = store.recent_events(max_events);

    std::set<std::string> sessions;
    for (const auto& ev : rows) {
        if (bounded) {
            if (ev.created_epoch_ms < window_start_epoch_ms) continue;
            if (window_end_epoch_ms > 0 && ev.created_epoch_ms > window_end_epoch_ms) {
                continue;
            }
        }
        ++summary.event_count;
        if (!ev.session_id.empty()) sessions.insert(ev.session_id);
        ++summary.by_severity[ev.severity];
        ++summary.by_source[ev.source];
        ++summary.by_event_type[ev.event_type];
    }

    summary.session_count = sessions.size();
    return summary;
}

nlohmann::json to_json(const ReportSummary& summary) {
    return nlohmann::json{
        {"window_start_epoch_ms", summary.window_start_epoch_ms},
        {"window_end_epoch_ms", summary.window_end_epoch_ms},
        {"session_count", summary.session_count},
        {"event_count", summary.event_count},
        {"by_severity", summary.by_severity},
        {"by_source", summary.by_source},
        {"by_event_type", summary.by_event_type},
    };
}

std::string format_weekly_report(const ReportSummary& summary) {
    std::ostringstream out;
    out << "DivyaNetra V2 Weekly Summary\n"
        << "Sessions : " << summary.session_count << "\n"
        << "Events   : " << summary.event_count << "\n";

    out << "By Severity:\n";
    for (const auto& [k, v] : summary.by_severity) {
        out << "  - " << k << ": " << v << "\n";
    }

    out << "By Source:\n";
    for (const auto& [k, v] : summary.by_source) {
        out << "  - " << k << ": " << v << "\n";
    }

    out << "By Event Type:\n";
    for (const auto& [k, v] : summary.by_event_type) {
        out << "  - " << k << ": " << v << "\n";
    }
    return out.str();
}

void write_json_report(const ReportSummary& summary,
                       const fs::path& output_path) {
    if (output_path.has_parent_path()) {
        fs::create_directories(output_path.parent_path());
    }
    std::ofstream out(output_path);
    if (!out) {
        throw std::runtime_error("Cannot write report file: " + output_path.string());
    }
    out << to_json(summary).dump(2) << '\n';
}

}  // namespace dn
