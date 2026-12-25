#pragma once
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace dn {

enum class HostClass { DevelopmentHost, JetsonTarget, OtherLinux, Unsupported };

const char* to_string(HostClass host);

// os_ids is ID plus ID_LIKE from os-release, separated by spaces.
HostClass classify(const std::string& os_ids, const std::string& arch,
                   bool jetson);

struct Environment {
    std::string os_name = "unknown";
    std::string os_ids;
    std::string kernel = "unknown";
    std::string arch = "unknown";
    unsigned cpu_threads = 0;
    std::uintmax_t ram_total_mb = 0;
    std::uintmax_t ram_available_mb = 0;
    std::uintmax_t disk_free_gb = 0;
    bool jetson = false;
    std::vector<std::string> video_devices;
    HostClass host = HostClass::Unsupported;
};

// Read-only. `root` lets tests supply fake system files.
Environment detect_environment(const std::filesystem::path& work_dir,
                               const std::filesystem::path& root = "/");

std::string format_report(const Environment& env);

}  // namespace dn
