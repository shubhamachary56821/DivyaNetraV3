#include "divyanetra/mode_controller.hpp"

#include <algorithm>
#include <utility>

namespace dn {

namespace {

std::vector<std::string> sorted_copy(std::vector<std::string> v) {
    std::sort(v.begin(), v.end());
    v.erase(std::unique(v.begin(), v.end()), v.end());
    return v;
}

}  // namespace

const char* to_string(SystemMode mode) {
    switch (mode) {
        case SystemMode::Standby:    return "STANDBY";
        case SystemMode::Monitoring: return "MONITORING";
        case SystemMode::Custom:     return "CUSTOM";
    }
    return "STANDBY";
}

ModeController::ModeController(std::unique_ptr<CameraController> cameras,
                               EventStore* store,
                               std::string session_id)
    : cameras_(std::move(cameras)),
      store_(store),
      session_id_(std::move(session_id)) {}

bool ModeController::apply_mode(SystemMode target,
                                const std::vector<std::string>& cams,
                                bool force_reconfigure) {
    const auto normalized_cams = sorted_copy(cams);
    if (!force_reconfigure && mode_ == target &&
        active_cams_ == normalized_cams && !stop_retry_pending_) {
        return true;
    }

    if (cameras_ && !cameras_->stop_cameras()) {
        stop_retry_pending_ = true;
        emit_event("ERROR", "ModeController", "CAMERA_STOP_FAILED",
                   "{\"target_mode\":\"" + std::string(to_string(target)) + "\"}");
        return false;
    }
    stop_retry_pending_ = false;

    if (cameras_ && !cameras_->start_cameras(normalized_cams)) {
        mode_ = SystemMode::Standby;
        active_cams_.clear();
        emit_event("ERROR", "ModeController", "CAMERA_START_FAILED",
                   "{\"target_mode\":\"" + std::string(to_string(target)) + "\"}");
        return false;
    }

    mode_ = target;
    active_cams_ = normalized_cams;
    emit_event("INFO", "ModeController", "MODE_CHANGED",
               "{\"mode\":\"" + std::string(to_string(mode_)) + "\"}");
    return true;
}

bool ModeController::activate_monitoring(const std::vector<std::string>& camera_ids) {
    std::lock_guard<std::mutex> lock(mutex_);
    return apply_mode(SystemMode::Monitoring, camera_ids, false);
}

bool ModeController::activate_custom(const std::vector<std::string>& camera_ids) {
    std::lock_guard<std::mutex> lock(mutex_);
    const auto normalized_cams = sorted_copy(camera_ids);
    const bool cams_changed = (mode_ == SystemMode::Custom &&
                               active_cams_ != normalized_cams);
    return apply_mode(SystemMode::Custom, normalized_cams, cams_changed);
}

bool ModeController::standby() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (mode_ == SystemMode::Standby && !stop_retry_pending_ &&
        active_cams_.empty()) {
        return true;
    }
    if (cameras_ && !cameras_->stop_cameras()) {
        stop_retry_pending_ = true;
        emit_event("ERROR", "ModeController", "STANDBY_STOP_RETRY_FAILED", "{}");
        return false;
    }
    stop_retry_pending_ = false;
    mode_ = SystemMode::Standby;
    active_cams_.clear();
    emit_event("INFO", "ModeController", "MODE_CHANGED", "{\"mode\":\"STANDBY\"}");
    return true;
}

bool ModeController::poll_health() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (mode_ == SystemMode::Standby) return true;
    if (cameras_ && cameras_->has_camera_error()) {
        emit_event("ERROR", "CameraController", "CAMERA_ERROR_FALLBACK",
                   "{\"previous_mode\":\"" + std::string(to_string(mode_)) + "\"}");
        cameras_->stop_cameras();
        mode_ = SystemMode::Standby;
        active_cams_.clear();
        return false;
    }
    return true;
}

void ModeController::emit_event(const std::string& severity,
                                const std::string& source,
                                const std::string& event_type,
                                const std::string& payload_json) {
    if (!store_) return;
    store_->record_event(session_id_, severity, source, event_type, payload_json);
}

SystemMode ModeController::mode() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return mode_;
}

std::vector<std::string> ModeController::active_cameras() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return active_cams_;
}

bool ModeController::stop_retry_pending() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return stop_retry_pending_;
}

}  // namespace dn
