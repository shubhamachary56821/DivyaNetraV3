#include "divyanetra/camera.hpp"

#include <algorithm>
#include <utility>

#include <opencv2/videoio.hpp>

namespace dn {

namespace {

std::int64_t now_epoch_ms() {
    using namespace std::chrono;
    return duration_cast<milliseconds>(system_clock::now().time_since_epoch())
        .count();
}

class OpenCvCameraBackend final : public CameraBackend {
public:
    bool open(const CameraConfig& cfg) override {
        close();
        if (!cap_.open(cfg.device_index, cv::CAP_V4L2)) {
            if (!cap_.open(cfg.device_index)) return false;
        }
        cap_.set(cv::CAP_PROP_FRAME_WIDTH, static_cast<double>(cfg.width));
        cap_.set(cv::CAP_PROP_FRAME_HEIGHT, static_cast<double>(cfg.height));
        cap_.set(cv::CAP_PROP_FPS, cfg.fps);
        return cap_.isOpened();
    }

    void close() override {
        if (cap_.isOpened()) cap_.release();
    }

    bool read(cv::Mat& out_frame) override {
        if (!cap_.isOpened()) return false;
        cv::Mat frame;
        if (!cap_.read(frame) || frame.empty()) return false;
        out_frame = std::move(frame);
        return true;
    }

private:
    cv::VideoCapture cap_;
};

}  // namespace

const char* to_string(CameraState state) {
    switch (state) {
        case CameraState::Stopped:      return "STOPPED";
        case CameraState::Running:      return "RUNNING";
        case CameraState::Reconnecting: return "RECONNECTING";
        case CameraState::Error:        return "ERROR";
    }
    return "UNKNOWN";
}

FrameBuffer::FrameBuffer(std::size_t capacity)
    : capacity_(std::max<std::size_t>(1, capacity)) {}

void FrameBuffer::push(cv::Mat frame, std::chrono::steady_clock::time_point ts,
                       std::int64_t epoch_ms) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (queue_.size() >= capacity_) {
        queue_.pop_front();
        ++dropped_;
    }
    FrameSample sample;
    sample.image = std::move(frame);
    sample.sequence = next_seq_++;
    sample.steady_ts = ts;
    sample.epoch_ms = epoch_ms;
    queue_.push_back(std::move(sample));
}

std::optional<FrameSample> FrameBuffer::pop_latest() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (queue_.empty()) return std::nullopt;
    FrameSample latest = std::move(queue_.back());
    queue_.clear();
    return latest;
}

void FrameBuffer::clear() {
    std::lock_guard<std::mutex> lock(mutex_);
    queue_.clear();
}

std::size_t FrameBuffer::size() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return queue_.size();
}

std::uint64_t FrameBuffer::dropped_count() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return dropped_;
}

CameraStream::CameraStream(CameraConfig cfg, std::unique_ptr<CameraBackend> backend)
    : cfg_(std::move(cfg)),
      backend_(std::move(backend)),
      buffer_(cfg_.queue_capacity) {}

CameraStream::~CameraStream() { stop(); }

bool CameraStream::start() {
    stop();
    if (!backend_ || !backend_->open(cfg_)) {
        std::lock_guard<std::mutex> lock(state_mutex_);
        state_ = CameraState::Error;
        return false;
    }
    {
        std::lock_guard<std::mutex> lock(state_mutex_);
        state_ = CameraState::Running;
        reconnect_attempts_ = 0;
    }
    buffer_.clear();
    running_.store(true);
    worker_ = std::thread(&CameraStream::capture_loop, this);
    return true;
}

void CameraStream::stop() {
    running_.store(false);
    if (worker_.joinable()) worker_.join();
    if (backend_) backend_->close();
    buffer_.clear();
    std::lock_guard<std::mutex> lock(state_mutex_);
    state_ = CameraState::Stopped;
}

FrameResult CameraStream::get_frame() {
    CameraState st = state();
    if (st == CameraState::Reconnecting || st == CameraState::Error) {
        // Do not return stale frames from before a disconnect.
        return FrameResult{FrameStatus::Disconnected, st, std::nullopt};
    }
    auto sample = buffer_.pop_latest();
    if (!sample.has_value()) {
        return FrameResult{FrameStatus::Empty, st, std::nullopt};
    }
    return FrameResult{FrameStatus::Ok, st, std::move(sample)};
}

CameraState CameraStream::state() const {
    std::lock_guard<std::mutex> lock(state_mutex_);
    return state_;
}

int CameraStream::reconnect_attempts() const {
    std::lock_guard<std::mutex> lock(state_mutex_);
    return reconnect_attempts_;
}

std::uint64_t CameraStream::dropped_frames() const {
    return buffer_.dropped_count();
}

void CameraStream::capture_loop() {
    const auto frame_delay =
        cfg_.fps > 0.0
            ? std::chrono::milliseconds(static_cast<int>(1000.0 / cfg_.fps))
            : std::chrono::milliseconds(33);

    while (running_.load()) {
        cv::Mat frame;
        if (backend_->read(frame) && !frame.empty()) {
            buffer_.push(std::move(frame), std::chrono::steady_clock::now(),
                         now_epoch_ms());
            std::this_thread::sleep_for(std::min(frame_delay,
                                                 std::chrono::milliseconds(50)));
            continue;
        }

        // Disconnect / read failure path: clear stale frames first.
        buffer_.clear();
        backend_->close();

        bool recovered = false;
        while (running_.load()) {
            int attempt = 0;
            {
                std::lock_guard<std::mutex> lock(state_mutex_);
                if (reconnect_attempts_ >= cfg_.max_reconnect_attempts) {
                    state_ = CameraState::Error;
                    running_.store(false);
                    break;
                }
                ++reconnect_attempts_;
                attempt = reconnect_attempts_;
                state_ = CameraState::Reconnecting;
            }
            (void)attempt;

            std::this_thread::sleep_for(cfg_.reconnect_backoff);
            if (!running_.load()) break;

            if (backend_->open(cfg_)) {
                std::lock_guard<std::mutex> lock(state_mutex_);
                state_ = CameraState::Running;
                recovered = true;
                break;
            }
        }
        if (!recovered) break;
    }
}

std::vector<int> discover_cameras(int max_index) {
    std::vector<int> found;
    for (int i = 0; i < max_index; ++i) {
        cv::VideoCapture cap;
        bool ok = cap.open(i, cv::CAP_V4L2) || cap.open(i);
        if (ok && cap.isOpened()) {
            found.push_back(i);
            cap.release();
        }
    }
    return found;
}

std::unique_ptr<CameraBackend> make_opencv_backend() {
    return std::make_unique<OpenCvCameraBackend>();
}

}  // namespace dn
