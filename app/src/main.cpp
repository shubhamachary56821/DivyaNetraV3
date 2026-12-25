#include <chrono>
#include <exception>
#include <filesystem>
#include <iostream>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "divyanetra/camera.hpp"
#include "divyanetra/config.hpp"
#include "divyanetra/environment.hpp"
#include "divyanetra/event_store.hpp"
#include "divyanetra/logger.hpp"
#include "divyanetra/mode_controller.hpp"
#include "divyanetra/report.hpp"

namespace fs = std::filesystem;

namespace {

constexpr int kRuntimeError = 1;
constexpr int kUsageError = 2;
constexpr int kConfigError = 5;

void usage(std::ostream& out) {
    out << "Usage: divyanetra [--config FILE] [--override FILE]"
           " [--db FILE] [--report-json FILE]"
           " [--env-report] [--smoke-camera] [--help]\n";
}

class OpenCvModeCameraController final : public dn::CameraController {
public:
    explicit OpenCvModeCameraController(const dn::Config& cfg, dn::Logger& log)
        : cfg_(cfg), log_(log) {}

    bool start_cameras(const std::vector<std::string>& camera_ids) override {
        stop_cameras();
        for (const auto& id : camera_ids) {
            dn::CameraConfig cam_cfg;
            cam_cfg.name = id;
            cam_cfg.device_index =
                cfg_.get<int>("cameras." + id + ".device_index", 0);
            cam_cfg.width = cfg_.get<int>("cameras." + id + ".width", 640);
            cam_cfg.height = cfg_.get<int>("cameras." + id + ".height", 480);
            cam_cfg.fps = cfg_.get<double>("cameras." + id + ".fps", 15.0);
            cam_cfg.max_reconnect_attempts = 2;
            cam_cfg.reconnect_backoff = std::chrono::milliseconds(150);

            auto stream = std::make_unique<dn::CameraStream>(
                cam_cfg, dn::make_opencv_backend());
            if (!stream->start()) {
                log_.warning("Failed to start camera: " + id);
                stop_cameras();
                return false;
            }
            streams_.push_back(std::move(stream));
        }
        return true;
    }

    bool stop_cameras() override {
        for (auto& s : streams_) {
            if (s) s->stop();
        }
        streams_.clear();
        return true;
    }

    std::vector<std::string> active_cameras() const override {
        std::vector<std::string> ids;
        for (const auto& s : streams_) {
            if (s && s->state() == dn::CameraState::Running) {
                ids.push_back(s->config().name);
            }
        }
        return ids;
    }

    bool has_camera_error() const override {
        for (const auto& s : streams_) {
            if (s && s->state() == dn::CameraState::Error) return true;
        }
        return false;
    }

private:
    const dn::Config& cfg_;
    dn::Logger& log_;
    std::vector<std::unique_ptr<dn::CameraStream>> streams_;
};

}  // namespace

int main(int argc, char** argv) {
    const fs::path project = DN_PROJECT_DIR;
    fs::path base = project / "config" / "settings.json";
    fs::path override_file;
    fs::path db_path = project / "data" / "events.db";
    fs::path report_json;
    bool report_only = false;
    bool smoke_camera = false;

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--help" || arg == "-h") {
            usage(std::cout);
            return 0;
        }
        if (arg == "--env-report") {
            report_only = true;
        } else if (arg == "--smoke-camera") {
            smoke_camera = true;
        } else if (arg == "--config" && i + 1 < argc) {
            base = argv[++i];
        } else if (arg == "--override" && i + 1 < argc) {
            override_file = argv[++i];
        } else if (arg == "--db" && i + 1 < argc) {
            db_path = argv[++i];
        } else if (arg == "--report-json" && i + 1 < argc) {
            report_json = argv[++i];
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
        dn::EventStore store(db_path);
        const std::string session_id = "core-session";
        store.start_session(session_id, "STANDBY");

        auto cam_ctrl =
            std::make_unique<OpenCvModeCameraController>(config, log);
        dn::ModeController controller(std::move(cam_ctrl), &store, session_id);

        log.info("DivyaNetra core starting");
        log.info(std::string("Host: ") + dn::to_string(env.host) + " (" +
                 env.arch + ")");
        log.info("Configuration valid. Mode: STANDBY");

        if (smoke_camera) {
            log.info("Running opt-in camera smoke check (no frames saved)");
            if (controller.activate_custom({"camera_a"})) {
                std::this_thread::sleep_for(std::chrono::milliseconds(250));
                controller.poll_health();
                controller.standby();
            }
        }

        if (!report_json.empty()) {
            const auto summary = dn::build_report_summary(store);
            dn::write_json_report(summary, report_json);
            log.info("Wrote JSON report: " + report_json.string());
        }

        store.end_session(session_id, "COMPLETED");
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
