#include <gtest/gtest.h>

#include <memory>
#include <string>
#include <vector>

#include "divyanetra/mode_controller.hpp"
#include "temp_dir.hpp"

namespace {

class FakeCameraController final : public dn::CameraController {
public:
    bool fail_stop = false;
    bool error_flag = false;
    int start_calls = 0;
    int stop_calls = 0;
    std::vector<std::string> active;

    bool start_cameras(const std::vector<std::string>& camera_ids) override {
        ++start_calls;
        active = camera_ids;
        error_flag = false;
        return true;
    }

    bool stop_cameras() override {
        ++stop_calls;
        if (fail_stop) return false;
        active.clear();
        return true;
    }

    std::vector<std::string> active_cameras() const override { return active; }
    bool has_camera_error() const override { return error_flag; }
};

}  // namespace

TEST(ModeController, RetriesFailedCameraStopOnSubsequentStandby) {
    TempDir dir;
    dn::EventStore store(dir.path / "events.db");
    auto* cam_ptr = new FakeCameraController();
    dn::ModeController ctrl(std::unique_ptr<dn::CameraController>(cam_ptr),
                            &store, "s1");

    ASSERT_TRUE(ctrl.activate_monitoring({"camera_a"}));
    cam_ptr->fail_stop = true;
    EXPECT_FALSE(ctrl.standby());
    EXPECT_TRUE(ctrl.stop_retry_pending());

    // Audit #1: second standby() must retry stop instead of returning early.
    cam_ptr->fail_stop = false;
    EXPECT_TRUE(ctrl.standby());
    EXPECT_FALSE(ctrl.stop_retry_pending());
    EXPECT_EQ(ctrl.mode(), dn::SystemMode::Standby);
}

TEST(ModeController, CustomToCustomWithDifferentCamerasReconfigures) {
    auto cam = std::make_unique<FakeCameraController>();
    auto* cam_ptr = cam.get();
    dn::ModeController ctrl{std::move(cam)};

    ASSERT_TRUE(ctrl.activate_custom({"camera_a"}));
    const int starts_after_first = cam_ptr->start_calls;

    ASSERT_TRUE(ctrl.activate_custom({"camera_b"}));
    EXPECT_GT(cam_ptr->start_calls, starts_after_first);
    EXPECT_EQ(ctrl.active_cameras(), std::vector<std::string>{"camera_b"});
}

TEST(ModeController, PreservesEventSeverityAndFallsBackOnCameraError) {
    TempDir dir;
    dn::EventStore store(dir.path / "events.db");
    auto* cam_ptr = new FakeCameraController();
    dn::ModeController ctrl(std::unique_ptr<dn::CameraController>(cam_ptr),
                            &store, "s-err");

    ASSERT_TRUE(ctrl.activate_monitoring({"camera_a"}));
    ctrl.emit_event("HIGH", "FireModule", "SMOKE_ALERT");
    cam_ptr->error_flag = true;
    EXPECT_FALSE(ctrl.poll_health());
    EXPECT_EQ(ctrl.mode(), dn::SystemMode::Standby);

    auto recent = store.recent_events(5);
    bool found_error = false;
    for (const auto& ev : recent) {
        if (ev.source == "FireModule" && ev.severity == "ERROR") {
            found_error = true;
        }
    }
    EXPECT_TRUE(found_error);
}
