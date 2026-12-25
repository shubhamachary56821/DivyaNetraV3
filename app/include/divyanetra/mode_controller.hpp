#pragma once

#include <memory>
#include <mutex>
#include <string>
#include <vector>

#include "divyanetra/event_store.hpp"

namespace dn {

enum class SystemMode {
    Standby,
    Monitoring,
    Custom
};

const char* to_string(SystemMode mode);

class CameraController {
public:
    virtual ~CameraController() = default;
    virtual bool start_cameras(const std::vector<std::string>& camera_ids) = 0;
    virtual bool stop_cameras() = 0;
    virtual std::vector<std::string> active_cameras() const = 0;
    virtual bool has_camera_error() const = 0;
};

class ModeController {
public:
    ModeController(std::unique_ptr<CameraController> cameras,
                   EventStore* store = nullptr,
                   std::string session_id = "default");

    bool activate_monitoring(const std::vector<std::string>& camera_ids =
                                   {"camera_a", "camera_b"});
    bool activate_custom(const std::vector<std::string>& camera_ids);
    bool standby();

    // Checks camera health and falls back to STANDBY on ERROR.
    bool poll_health();

    // Preserves caller-supplied severity and source.
    void emit_event(const std::string& severity,
                    const std::string& source,
                    const std::string& event_type,
                    const std::string& payload_json = "{}");

    SystemMode mode() const;
    std::vector<std::string> active_cameras() const;
    bool stop_retry_pending() const;

private:
    bool apply_mode(SystemMode target, const std::vector<std::string>& cams,
                    bool force_reconfigure);

    std::unique_ptr<CameraController> cameras_;
    EventStore* store_;
    std::string session_id_;

    mutable std::mutex mutex_;
    SystemMode mode_ = SystemMode::Standby;
    std::vector<std::string> active_cams_;
    bool stop_retry_pending_ = false;
};

}  // namespace dn
