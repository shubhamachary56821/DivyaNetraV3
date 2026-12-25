#include <exception>
#include <filesystem>
#include <iostream>
#include <string>

#include "divyanetra/config.hpp"
#include "divyanetra/environment.hpp"
#include "divyanetra/logger.hpp"

namespace fs = std::filesystem;

namespace {

constexpr int kRuntimeError = 1;
constexpr int kUsageError = 2;
constexpr int kConfigError = 5;

void usage(std::ostream& out) {
    out << "Usage: divyanetra [--config FILE] [--override FILE]"
           " [--env-report] [--help]\n";
}

}  // namespace

int main(int argc, char** argv) {
    const fs::path project = DN_PROJECT_DIR;
    fs::path base = project / "config" / "settings.json";
    fs::path override_file;
    bool report_only = false;

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--help" || arg == "-h") {
            usage(std::cout);
            return 0;
        }
        if (arg == "--env-report") {
            report_only = true;
        } else if (arg == "--config" && i + 1 < argc) {
            base = argv[++i];
        } else if (arg == "--override" && i + 1 < argc) {
            override_file = argv[++i];
        } else {
            usage(std::cerr);
            return kUsageError;
        }
    }

    try {
        const dn::Environment env = dn::detect_environment(project);
        if (report_only) {
            std::cout << dn::format_report(env);
            return 0;
        }

        const dn::Config config = dn::Config::load(base, override_file);
        const int size_mb = config.get<int>("storage.maximum_log_size_mb", 10);
        if (size_mb < 1 || size_mb > 1024) {
            throw dn::ConfigError("maximum_log_size_mb must be 1 to 1024");
        }
        const bool backup = config.get<bool>("storage.backup_enabled", true);
        dn::LogLevel level;
        try {
            level = dn::parse_log_level(
                config.get<std::string>("application.log_level", "INFO"));
        } catch (const std::invalid_argument& error) {
            throw dn::ConfigError(error.what());
        }

        dn::Logger log(project / "data" / "logs" / "divyanetra-core.log",
                       static_cast<std::uintmax_t>(size_mb) * 1024 * 1024,
                       backup ? 3 : 0, level);
        log.info("DivyaNetra core starting");
        log.info(std::string("Host: ") + dn::to_string(env.host) + " (" +
                 env.arch + ")");
        log.info("Configuration valid. Mode: STANDBY");
        log.info("Cameras and AI are not implemented in the C++ core yet");
        log.info("Core shut down cleanly");
        return 0;
    } catch (const dn::ConfigError& error) {
        std::cerr << "Configuration error: " << error.what() << '\n';
        return kConfigError;
    } catch (const std::exception& error) {
        std::cerr << "Error: " << error.what() << '\n';
        return kRuntimeError;
    }
}
