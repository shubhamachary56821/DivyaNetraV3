#include "divyanetra/event_store.hpp"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <stdexcept>

#include <sqlite3.h>

namespace fs = std::filesystem;

namespace dn {

namespace {

std::int64_t now_epoch_ms() {
    using namespace std::chrono;
    return duration_cast<milliseconds>(system_clock::now().time_since_epoch())
        .count();
}

std::string upper_copy(const std::string& s) {
    std::string out = s;
    for (char& c : out) {
        c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    }
    return out;
}

}  // namespace

std::string normalize_severity(const std::string& raw) {
    const std::string s = upper_copy(raw);
    if (s == "DEBUG") return "DEBUG";
    if (s == "INFO" || s == "LOW") return "INFO";
    if (s == "WARNING" || s == "WARN" || s == "MEDIUM") return "WARNING";
    if (s == "ERROR" || s == "HIGH") return "ERROR";
    if (s == "CRITICAL" || s == "FATAL") return "CRITICAL";
    throw std::invalid_argument("Unsupported severity: " + raw);
}

EventStore::EventStore(const fs::path& db_path) {
    if (db_path != ":memory:" && db_path.has_parent_path()) {
        fs::create_directories(db_path.parent_path());
    }
    if (sqlite3_open(db_path.string().c_str(), &db_) != SQLITE_OK) {
        std::string msg = db_ ? sqlite3_errmsg(db_) : "out of memory";
        if (db_) sqlite3_close(db_);
        db_ = nullptr;
        throw std::runtime_error("Failed to open SQLite DB: " + msg);
    }
    sqlite3_busy_timeout(db_, 5000);
    exec_sql("PRAGMA journal_mode=WAL;");
    exec_sql("PRAGMA synchronous=NORMAL;");
    init_schema();
}

EventStore::~EventStore() {
    if (db_) {
        sqlite3_close(db_);
        db_ = nullptr;
    }
}

void EventStore::exec_sql(const char* sql) {
    char* err = nullptr;
    if (sqlite3_exec(db_, sql, nullptr, nullptr, &err) != SQLITE_OK) {
        std::string msg = err ? err : "sqlite3_exec failed";
        sqlite3_free(err);
        throw std::runtime_error("SQLite error: " + msg);
    }
}

void EventStore::init_schema() {
    exec_sql(
        "CREATE TABLE IF NOT EXISTS sessions ("
        "  session_id TEXT PRIMARY KEY,"
        "  mode TEXT NOT NULL,"
        "  status TEXT NOT NULL,"
        "  started_epoch_ms INTEGER NOT NULL,"
        "  ended_epoch_ms INTEGER"
        ");"
        "CREATE TABLE IF NOT EXISTS events ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "  session_id TEXT NOT NULL,"
        "  severity TEXT NOT NULL,"
        "  source TEXT NOT NULL,"
        "  event_type TEXT NOT NULL,"
        "  payload_json TEXT NOT NULL,"
        "  created_epoch_ms INTEGER NOT NULL"
        ");"
        "CREATE INDEX IF NOT EXISTS idx_events_session "
        "  ON events(session_id, id DESC);");
}

void EventStore::start_session(const std::string& session_id,
                               const std::string& mode) {
    std::lock_guard<std::mutex> lock(mutex_);
    const char* sql =
        "INSERT OR REPLACE INTO sessions "
        "(session_id, mode, status, started_epoch_ms, ended_epoch_ms) "
        "VALUES (?, ?, 'ACTIVE', ?, NULL);";
    sqlite3_stmt* stmt = nullptr;
    if (sqlite3_prepare_v2(db_, sql, -1, &stmt, nullptr) != SQLITE_OK) {
        throw std::runtime_error("Failed to prepare start_session");
    }
    const auto now = now_epoch_ms();
    sqlite3_bind_text(stmt, 1, session_id.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(stmt, 2, mode.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_int64(stmt, 3, now);
    const int rc = sqlite3_step(stmt);
    sqlite3_finalize(stmt);
    if (rc != SQLITE_DONE) {
        throw std::runtime_error("Failed to execute start_session");
    }
}

void EventStore::end_session(const std::string& session_id,
                             const std::string& status) {
    std::lock_guard<std::mutex> lock(mutex_);
    const char* sql =
        "UPDATE sessions SET status = ?, ended_epoch_ms = ? "
        "WHERE session_id = ?;";
    sqlite3_stmt* stmt = nullptr;
    if (sqlite3_prepare_v2(db_, sql, -1, &stmt, nullptr) != SQLITE_OK) {
        throw std::runtime_error("Failed to prepare end_session");
    }
    const auto now = now_epoch_ms();
    sqlite3_bind_text(stmt, 1, status.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_int64(stmt, 2, now);
    sqlite3_bind_text(stmt, 3, session_id.c_str(), -1, SQLITE_TRANSIENT);
    const int rc = sqlite3_step(stmt);
    sqlite3_finalize(stmt);
    if (rc != SQLITE_DONE) {
        throw std::runtime_error("Failed to execute end_session");
    }
}

std::int64_t EventStore::record_event(const std::string& session_id,
                                      const std::string& severity,
                                      const std::string& source,
                                      const std::string& event_type,
                                      const std::string& payload_json) {
    const std::string norm_sev = normalize_severity(severity);
    std::lock_guard<std::mutex> lock(mutex_);

    const char* sql =
        "INSERT INTO events "
        "(session_id, severity, source, event_type, payload_json, created_epoch_ms) "
        "VALUES (?, ?, ?, ?, ?, ?);";
    sqlite3_stmt* stmt = nullptr;
    if (sqlite3_prepare_v2(db_, sql, -1, &stmt, nullptr) != SQLITE_OK) {
        throw std::runtime_error("Failed to prepare record_event");
    }
    const auto now = now_epoch_ms();
    sqlite3_bind_text(stmt, 1, session_id.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(stmt, 2, norm_sev.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(stmt, 3, source.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(stmt, 4, event_type.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_text(stmt, 5, payload_json.c_str(), -1, SQLITE_TRANSIENT);
    sqlite3_bind_int64(stmt, 6, now);

    const int rc = sqlite3_step(stmt);
    sqlite3_finalize(stmt);
    if (rc != SQLITE_DONE) {
        throw std::runtime_error("Failed to execute record_event");
    }
    return sqlite3_last_insert_rowid(db_);
}

std::size_t EventStore::count_events(const std::string& session_id) const {
    std::lock_guard<std::mutex> lock(mutex_);
    const char* sql_all = "SELECT COUNT(*) FROM events;";
    const char* sql_ses = "SELECT COUNT(*) FROM events WHERE session_id = ?;";
    sqlite3_stmt* stmt = nullptr;
    const char* sql = session_id.empty() ? sql_all : sql_ses;
    if (sqlite3_prepare_v2(db_, sql, -1, &stmt, nullptr) != SQLITE_OK) {
        throw std::runtime_error("Failed to prepare count_events");
    }
    if (!session_id.empty()) {
        sqlite3_bind_text(stmt, 1, session_id.c_str(), -1, SQLITE_TRANSIENT);
    }
    std::size_t count = 0;
    if (sqlite3_step(stmt) == SQLITE_ROW) {
        count = static_cast<std::size_t>(sqlite3_column_int64(stmt, 0));
    }
    sqlite3_finalize(stmt);
    return count;
}

std::vector<EventRecord> EventStore::recent_events(std::size_t limit) const {
    std::lock_guard<std::mutex> lock(mutex_);
    const char* sql =
        "SELECT id, session_id, severity, source, event_type, "
        "payload_json, created_epoch_ms "
        "FROM events ORDER BY id DESC LIMIT ?;";
    sqlite3_stmt* stmt = nullptr;
    if (sqlite3_prepare_v2(db_, sql, -1, &stmt, nullptr) != SQLITE_OK) {
        throw std::runtime_error("Failed to prepare recent_events");
    }
    sqlite3_bind_int64(stmt, 1, static_cast<std::int64_t>(limit));
    std::vector<EventRecord> rows;
    while (sqlite3_step(stmt) == SQLITE_ROW) {
        EventRecord r;
        r.id = sqlite3_column_int64(stmt, 0);
        auto txt = [&](int col) -> std::string {
            const unsigned char* p = sqlite3_column_text(stmt, col);
            return p ? reinterpret_cast<const char*>(p) : "";
        };
        r.session_id = txt(1);
        r.severity = txt(2);
        r.source = txt(3);
        r.event_type = txt(4);
        r.payload_json = txt(5);
        r.created_epoch_ms = sqlite3_column_int64(stmt, 6);
        rows.push_back(std::move(r));
    }
    sqlite3_finalize(stmt);
    return rows;
}

}  // namespace dn
