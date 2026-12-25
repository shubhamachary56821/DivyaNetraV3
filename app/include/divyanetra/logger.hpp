#pragma once
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>

namespace dn {

enum class LogLevel { Debug, Info, Warning, Error, Critical };

LogLevel parse_log_level(const std::string& name);

// Thread-safe logger with size-based rotation.
// The file receives every level; the console respects console_level.
class Logger {
public:
    Logger(std::filesystem::path file, std::uintmax_t max_bytes,
           int backups, LogLevel console_level = LogLevel::Info);

    void log(LogLevel level, const std::string& message);
    void debug(const std::string& m)    { log(LogLevel::Debug, m); }
    void info(const std::string& m)     { log(LogLevel::Info, m); }
    void warning(const std::string& m)  { log(LogLevel::Warning, m); }
    void error(const std::string& m)    { log(LogLevel::Error, m); }
    void critical(const std::string& m) { log(LogLevel::Critical, m); }

private:
    void open();
    void rotate();

    std::filesystem::path file_;
    std::uintmax_t max_bytes_;
    int backups_;
    LogLevel console_level_;
    std::uintmax_t size_ = 0;
    std::ofstream out_;
    std::mutex mutex_;
};

}  // namespace dn
