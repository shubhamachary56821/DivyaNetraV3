#include "divyanetra/environment.hpp"

#include <sys/utsname.h>

#include <algorithm>
#include <cctype>
#include <fstream>
#include <iterator>
#include <sstream>
#include <system_error>
#include <thread>

namespace fs = std::filesystem;

namespace dn {
namespace {

std::string read_all(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), {}};
}

std::string field(const std::string& text, const std::string& key) {
    std::istringstream lines(text);
    std::string line;
    while (std::getline(lines, line)) {
        if (line.rfind(key + "=", 0) != 0) continue;
        std::string value = line.substr(key.size() + 1);
        if (value.size() >= 2 && value.front() == '"' && value.back() == '"') {
            value = value.substr(1, value.size() - 2);
        }
        return value;
    }
    return "";
}

std::uintmax_t meminfo_mb(const std::string& text, const std::string& key) {
    std::istringstream words(text);
    std::string word;
    while (words >> word) {
        std::uintmax_t kib = 0;
        if (word == key + ":" && words >> kib) return kib / 1024;
    }
    return 0;
}

bool is_video_node(const std::string& name) {
    return name.size() > 5 && name.rfind("video", 0) == 0 &&
           std::all_of(name.begin() + 5, name.end(),
                       [](unsigned char c) { return std::isdigit(c) != 0; });
}

}  // namespace

const char* to_string(HostClass host) {
    switch (host) {
        case HostClass::DevelopmentHost: return "DEVELOPMENT_HOST";
        case HostClass::JetsonTarget:    return "JETSON_TARGET";
        case HostClass::OtherLinux:      return "OTHER_LINUX";
        case HostClass::Unsupported:     return "UNSUPPORTED";
    }
    return "UNSUPPORTED";
}

HostClass classify(const std::string& os_ids, const std::string& arch,
                   bool jetson) {
    const std::string ids = " " + os_ids + " ";
    if (ids.find(" ubuntu ") == std::string::npos &&
        ids.find(" debian ") == std::string::npos) {
        return HostClass::Unsupported;
    }
    if (jetson && arch == "aarch64") return HostClass::JetsonTarget;
    if (arch == "x86_64") return HostClass::DevelopmentHost;
    return HostClass::OtherLinux;
}

Environment detect_environment(const fs::path& work_dir, const fs::path& root) {
    Environment env;

    const std::string os = read_all(root / "etc/os-release");
    if (!field(os, "PRETTY_NAME").empty()) {
        env.os_name = field(os, "PRETTY_NAME");
    }
    env.os_ids = field(os, "ID") + " " + field(os, "ID_LIKE");

    utsname system{};
    if (uname(&system) == 0) {
        env.kernel = system.release;
        env.arch = system.machine;
    }
    env.cpu_threads = std::thread::hardware_concurrency();

    const std::string memory = read_all(root / "proc/meminfo");
    env.ram_total_mb = meminfo_mb(memory, "MemTotal");
    env.ram_available_mb = meminfo_mb(memory, "MemAvailable");

    std::error_code ec;
    const fs::space_info space = fs::space(work_dir, ec);
    if (!ec) env.disk_free_gb = space.available >> 30;

    std::string model = read_all(root / "proc/device-tree/model");
    std::transform(model.begin(), model.end(), model.begin(),
                   [](unsigned char c) { return std::tolower(c); });
    env.jetson = fs::exists(root / "etc/nv_tegra_release", ec) ||
                 model.find("jetson") != std::string::npos;

    for (fs::directory_iterator it(root / "dev", ec), end;
         !ec && it != end; it.increment(ec)) {
        const std::string name = it->path().filename().string();
        if (is_video_node(name)) env.video_devices.push_back("/dev/" + name);
    }
    std::sort(env.video_devices.begin(), env.video_devices.end());

    env.host = classify(env.os_ids, env.arch, env.jetson);
    return env;
}

std::string format_report(const Environment& env) {
    std::ostringstream out;
    out << "OS             : " << env.os_name << '\n'
        << "Kernel         : " << env.kernel << '\n'
        << "Architecture   : " << env.arch << '\n'
        << "CPU threads    : " << env.cpu_threads << '\n'
        << "RAM total (MB) : " << env.ram_total_mb << '\n'
        << "RAM free (MB)  : " << env.ram_available_mb << '\n'
        << "Disk free (GB) : " << env.disk_free_gb << '\n'
        << "Jetson         : " << (env.jetson ? "yes" : "no") << '\n'
        << "Video devices  : ";
    if (env.video_devices.empty()) out << "none";
    for (const auto& device : env.video_devices) out << device << ' ';
    out << '\n' << "Classification : " << to_string(env.host) << '\n';
    return out.str();
}

}  // namespace dn
