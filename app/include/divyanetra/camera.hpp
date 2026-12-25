#pragma once

#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

#include <opencv2/core.hpp>

namespace dn {

enum class CameraState {
    Stopped,
    Running,
    Reconnecting,
    Error
};

enum class FrameStatus {
    Ok,
    Disconnected,
    Empty
};

const char* to_string(CameraState state);

struct CameraConfig {
    std::string name = "camera_a";
    int device_index = 0;
    int width = 640;
    int height = 480;
    double fps = 15.0;
    std::size_t queue_capacity = 4;
    int max_reconnect_attempts = 5;
    std::chrono::milliseconds reconnect_backoff{250};
};

struct FrameSample {
    cv::Mat image;
    std::uint64_t sequence = 0;
    std::chrono::steady_clock::time_point steady_ts{};
    std::int64_t epoch_ms = 0;
};

struct FrameResult {
    FrameStatus status = FrameStatus::Empty;
    CameraState state = CameraState::Stopped;
    std::optional<FrameSample> frame;
};

class CameraBackend {
public:
    virtual ~CameraBackend() = default;
    virtual bool open(const CameraConfig& cfg) = 0;
    virtual void close() = 0;
    virtual bool read(cv::Mat& out_frame) = 0;
};

// Bounded drop-oldest frame buffer. Clears queued frames on disconnect/reset
// so callers never receive stale pre-disconnect frames.
class FrameBuffer {
public:
    explicit FrameBuffer(std::size_t capacity);

    void push(cv::Mat frame, std::chrono::steady_clock::time_point ts,
              std::int64_t epoch_ms);
    std::optional<FrameSample> pop_latest();
    void clear();
    std::size_t size() const;
    std::uint64_t dropped_count() const;

private:
    std::size_t capacity_;
    std::uint64_t next_seq_ = 1;
    std::uint64_t dropped_ = 0;
    std::deque<FrameSample> queue_;
    mutable std::mutex mutex_;
};

class CameraStream {
public:
    CameraStream(CameraConfig cfg, std::unique_ptr<CameraBackend> backend);
    ~CameraStream();

    CameraStream(const CameraStream&) = delete;
    CameraStream& operator=(const CameraStream&) = delete;

    bool start();
    void stop();

    FrameResult get_frame();
    CameraState state() const;
    int reconnect_attempts() const;
    std::uint64_t dropped_frames() const;
    const CameraConfig& config() const { return cfg_; }

private:
    void capture_loop();

    CameraConfig cfg_;
    std::unique_ptr<CameraBackend> backend_;
    FrameBuffer buffer_;

    mutable std::mutex state_mutex_;
    CameraState state_ = CameraState::Stopped;
    int reconnect_attempts_ = 0;

    std::atomic<bool> running_{false};
    std::thread worker_;
};

// Probes /dev/video* nodes via OpenCV and returns indices that open cleanly.
std::vector<int> discover_cameras(int max_index = 8);

// Factory for real V4L2/OpenCV camera backend.
std::unique_ptr<CameraBackend> make_opencv_backend();

}  // namespace dn
