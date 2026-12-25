#include <gtest/gtest.h>

#include <atomic>
#include <chrono>
#include <memory>
#include <thread>

#include "divyanetra/camera.hpp"

namespace {

class MockCameraBackend final : public dn::CameraBackend {
public:
    MockCameraBackend(int fail_after_reads, bool reopen_succeeds)
        : fail_after_reads_(fail_after_reads), reopen_succeeds_(reopen_succeeds) {}

    bool open(const dn::CameraConfig& /*cfg*/) override {
        ++open_calls_;
        if (open_calls_ == 1) {
            is_open_ = true;
            reads_since_open_ = 0;
            return true;
        }
        is_open_ = reopen_succeeds_;
        reads_since_open_ = 0;
        return reopen_succeeds_;
    }

    void close() override { is_open_ = false; }

    bool read(cv::Mat& out_frame) override {
        if (!is_open_) return false;
        if (fail_after_reads_ >= 0 && reads_since_open_ >= fail_after_reads_) {
            return false;
        }
        ++reads_since_open_;
        out_frame = cv::Mat(240, 320, CV_8UC3, cv::Scalar(10, 20, 30));
        return true;
    }

    int open_calls() const { return open_calls_.load(); }

private:
    int fail_after_reads_;
    bool reopen_succeeds_;
    bool is_open_ = false;
    int reads_since_open_ = 0;
    std::atomic<int> open_calls_{0};
};

}  // namespace

TEST(FrameBuffer, DropsOldestWhenFull) {
    dn::FrameBuffer buf(2);
    auto now = std::chrono::steady_clock::now();
    buf.push(cv::Mat(10, 10, CV_8UC1, cv::Scalar(1)), now, 100);
    buf.push(cv::Mat(10, 10, CV_8UC1, cv::Scalar(2)), now, 200);
    buf.push(cv::Mat(10, 10, CV_8UC1, cv::Scalar(3)), now, 300);

    EXPECT_EQ(buf.dropped_count(), 1u);
    auto latest = buf.pop_latest();
    ASSERT_TRUE(latest.has_value());
    EXPECT_EQ(latest->sequence, 3u);
    EXPECT_EQ(latest->image.at<std::uint8_t>(0, 0), 3);
    EXPECT_FALSE(buf.pop_latest().has_value());
}

TEST(CameraStream, CapturesFramesWithTimestamps) {
    dn::CameraConfig cfg;
    cfg.queue_capacity = 4;
    cfg.fps = 30.0;
    auto backend = std::make_unique<MockCameraBackend>(-1, true);
    dn::CameraStream stream(cfg, std::move(backend));

    ASSERT_TRUE(stream.start());
    std::this_thread::sleep_for(std::chrono::milliseconds(80));
    auto res = stream.get_frame();
    EXPECT_EQ(res.status, dn::FrameStatus::Ok);
    ASSERT_TRUE(res.frame.has_value());
    EXPECT_GT(res.frame->epoch_ms, 0);
    EXPECT_FALSE(res.frame->image.empty());
    stream.stop();
    EXPECT_EQ(stream.state(), dn::CameraState::Stopped);
}

TEST(CameraStream, ClearsStaleFramesOnDisconnectAndEntersErrorAfterRetries) {
    dn::CameraConfig cfg;
    cfg.queue_capacity = 4;
    cfg.fps = 60.0;
    cfg.max_reconnect_attempts = 2;
    cfg.reconnect_backoff = std::chrono::milliseconds(15);

    auto backend = std::make_unique<MockCameraBackend>(2, false);
    dn::CameraStream stream(cfg, std::move(backend));

    ASSERT_TRUE(stream.start());
    std::this_thread::sleep_for(std::chrono::milliseconds(220));

    EXPECT_EQ(stream.state(), dn::CameraState::Error);
    EXPECT_EQ(stream.reconnect_attempts(), 2);

    auto res = stream.get_frame();
    EXPECT_EQ(res.status, dn::FrameStatus::Disconnected);
    EXPECT_FALSE(res.frame.has_value());
    stream.stop();
}
