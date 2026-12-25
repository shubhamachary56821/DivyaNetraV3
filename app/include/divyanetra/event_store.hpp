#pragma once

#include <cstdint>
#include <filesystem>
#include <mutex>
#include <string>
#include <vector>

struct sqlite3;

namespace dn {

struct EventRecord {
    std::int64_t id = 0;
    std::string session_id;
    std::string severity;
    std::string source;
    std::string event_type;
    std::string payload_json;
    std::int64_t created_epoch_ms = 0;
};

// Normalizes config severities (LOW/MEDIUM/HIGH) alongside standard levels.
std::string normalize_severity(const std::string& raw);

class EventStore {
public:
    explicit EventStore(const std::filesystem::path& db_path);
    ~EventStore();

    EventStore(const EventStore&) = delete;
    EventStore& operator=(const EventStore&) = delete;

    void start_session(const std::string& session_id, const std::string& mode);
    void end_session(const std::string& session_id, const std::string& status);

    std::int64_t record_event(const std::string& session_id,
                              const std::string& severity,
                              const std::string& source,
                              const std::string& event_type,
                              const std::string& payload_json = "{}");

    std::size_t count_events(const std::string& session_id = {}) const;
    std::vector<EventRecord> recent_events(std::size_t limit = 20) const;

private:
    void exec_sql(const char* sql);
    void init_schema();

    sqlite3* db_ = nullptr;
    mutable std::mutex mutex_;
};

}  // namespace dn
