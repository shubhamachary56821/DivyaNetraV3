#include "divyanetra/logger.hpp"

#include <algorithm>
#include <chrono>
#include <ctime>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <system_error>

namespace fs = std::filesystem;

namespace dn {
namespace {

const char* level_name(LogLevel level) {
    switch (level) {
        case LogLevel::Debug:    return "DEBUG";
        case LogLevel::Info:     return "INFO";
        case LogLevel::Warning:  return "WARNING";
        case LogLevel::Error:    return "ERROR";
        case LogLevel::Critical: return "CRITICAL";
    }
    return "UNKNOWN";
}

std::string timestamp() {
    const std::time_t now = std::chrono::system_clock::to_time_t(
        std::chrono::system_clock::now());
    std::tm parts{};
    localtime_r(&now, &parts);
    std::ostringstream text;
    text << std::put_time(&parts, "%Y-%m-%d %H:%M:%S");
    return text.str();
}

}  // namespace

LogLevel parse_log_level(const std::string& name) {
    for (LogLevel level : {LogLevel::Debug, LogLevel::Info,
                           LogLevel::Warning, LogLevel::Error,
                           LogLevel::Critical}) {
        if (name == level_name(level)) return level;
    }
    throw std::invalid_argument("Unknown log level: " + name);
}

Logger::Logger(fs::path file, std::uintmax_t max_bytes, int backups,
               LogLevel console_level)
    : file_(std::move(file)), max_bytes_(max_bytes),
      backups_(std::max(0, backups)), console_level_(console_level) {
    if (file_.has_parent_path()) fs::create_directories(file_.parent_path());
    open();
    if (!out_) {
        throw std::runtime_error("Cannot open log file: " + file_.string());
    }
}

void Logger::open() {
    out_.open(file_, std::ios::app);
    std::error_code ec;
    const auto size = fs::file_size(file_, ec);
    size_ = ec ? 0 : size;
}

void Logger::rotate() {
    out_.close();
    std::error_code ec;  // a failed rotation must not stop the application
    if (backups_ == 0) {
        fs::remove(file_, ec);
    } else {
        for (int i = backups_ - 1; i >= 1; --i) {
            fs::rename(file_.string() + "." + std::to_string(i),
                       file_.string() + "." + std::to_string(i + 1), ec);
        }
        fs::rename(file_, file_.string() + ".1", ec);
    }
    open();
}

void Logger::log(LogLevel level, const std::string& message) {
    // One event per line, even if the message contains line breaks.
    std::string clean = message;
    std::replace(clean.begin(), clean.end(), '\n', ' ');
    std::replace(clean.begin(), clean.end(), '\r', ' ');

    std::lock_guard<std::mutex> lock(mutex_);
    std::ostringstream line;
    line << timestamp() << " | " << std::left << std::setw(8)
         << level_name(level) << " | " << clean << '\n';
    const std::string text = line.str();

    if (level >= console_level_) std::cerr << text;
    if (max_bytes_ > 0 && size_ > 0 && size_ + text.size() > max_bytes_) {
        rotate();
    }
    out_ << text << std::flush;
    size_ += text.size();
}

}  // namespace dn
