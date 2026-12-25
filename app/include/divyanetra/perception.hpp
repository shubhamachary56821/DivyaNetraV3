#pragma once

#include <chrono>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

#include <opencv2/core.hpp>

#include "divyanetra/camera.hpp"

namespace dn {

struct BoundingBox {
    int x = 0;
    int y = 0;
    int width = 0;
    int height = 0;
};

struct Detection {
    std::string module;      // e.g. "motion_detection", "person_detection"
    std::string label;       // e.g. "motion", "person", "fire", "smoke"
    double confidence = 0.0; // [0.0, 1.0]
    BoundingBox bbox{};
};

struct FrameAnalysis {
    std::uint64_t frame_sequence = 0;
    std::string backend_name;
    double elapsed_ms = 0.0;
    std::vector<Detection> detections;
};

struct PerceptionConfig {
    bool motion_enabled = true;
    double motion_confidence_threshold = 0.25;
    int diff_threshold = 28;
    int min_contour_area = 600;
};

class InferenceBackend {
public:
    virtual ~InferenceBackend() = default;
    virtual const char* name() const = 0;
    virtual std::vector<Detection> infer(const cv::Mat& bgr_frame) = 0;
    virtual void reset() = 0;
};

// CPU-only OpenCV frame-differencing backend for dev hosts and fallback.
class CpuMotionBackend final : public InferenceBackend {
public:
    explicit CpuMotionBackend(PerceptionConfig cfg = {});

    const char* name() const override { return "cpu_motion_opencv"; }
    std::vector<Detection> infer(const cv::Mat& bgr_frame) override;
    void reset() override;

private:
    PerceptionConfig cfg_;
    cv::Mat prev_gray_;
};

class PerceptionPipeline {
public:
    PerceptionPipeline(std::unique_ptr<InferenceBackend> backend,
                       double confidence_threshold = 0.25);

    FrameAnalysis analyze(const FrameSample& sample);
    void reset();
    const char* backend_name() const;

private:
    std::unique_ptr<InferenceBackend> backend_;
    double confidence_threshold_;
};

}  // namespace dn
