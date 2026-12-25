#include "divyanetra/perception.hpp"

#include <algorithm>
#include <utility>

#include <opencv2/imgproc.hpp>

namespace dn {

CpuMotionBackend::CpuMotionBackend(PerceptionConfig cfg)
    : cfg_(std::move(cfg)) {}

void CpuMotionBackend::reset() {
    prev_gray_.release();
}

std::vector<Detection> CpuMotionBackend::infer(const cv::Mat& bgr_frame) {
    std::vector<Detection> results;
    if (!cfg_.motion_enabled || bgr_frame.empty()) {
        return results;
    }

    cv::Mat gray;
    if (bgr_frame.channels() == 1) {
        gray = bgr_frame;
    } else if (bgr_frame.channels() == 3) {
        cv::cvtColor(bgr_frame, gray, cv::COLOR_BGR2GRAY);
    } else if (bgr_frame.channels() == 4) {
        cv::cvtColor(bgr_frame, gray, cv::COLOR_BGRA2GRAY);
    } else {
        return results;
    }

    cv::Mat blurred;
    cv::GaussianBlur(gray, blurred, cv::Size(11, 11), 0);

    if (prev_gray_.empty() || prev_gray_.size() != blurred.size()) {
        prev_gray_ = std::move(blurred);
        return results;
    }

    cv::Mat delta;
    cv::absdiff(prev_gray_, blurred, delta);
    prev_gray_ = std::move(blurred);

    cv::Mat thresh;
    cv::threshold(delta, thresh, cfg_.diff_threshold, 255, cv::THRESH_BINARY);
    cv::dilate(thresh, thresh, cv::Mat(), cv::Point(-1, -1), 2);

    std::vector<std::vector<cv::Point>> contours;
    cv::findContours(thresh, contours, cv::RETR_EXTERNAL,
                     cv::CHAIN_APPROX_SIMPLE);

    const double frame_area =
        static_cast<double>(std::max(1, gray.rows * gray.cols));

    for (const auto& contour : contours) {
        const double area = cv::contourArea(contour);
        if (area < static_cast<double>(cfg_.min_contour_area)) continue;

        const cv::Rect rect = cv::boundingRect(contour);
        const double ratio = std::min(1.0, area / (frame_area * 0.25));
        const double conf = std::clamp(0.35 + 0.65 * ratio, 0.0, 1.0);

        Detection det;
        det.module = "motion_detection";
        det.label = "motion";
        det.confidence = conf;
        det.bbox = BoundingBox{rect.x, rect.y, rect.width, rect.height};
        results.push_back(std::move(det));
    }

    return results;
}

PerceptionPipeline::PerceptionPipeline(std::unique_ptr<InferenceBackend> backend,
                                       double confidence_threshold)
    : backend_(std::move(backend)),
      confidence_threshold_(std::clamp(confidence_threshold, 0.0, 1.0)) {}

FrameAnalysis PerceptionPipeline::analyze(const FrameSample& sample) {
    const auto t0 = std::chrono::steady_clock::now();

    FrameAnalysis out;
    out.frame_sequence = sample.sequence;
    out.backend_name = backend_ ? backend_->name() : "none";

    if (backend_ && !sample.image.empty()) {
        auto raw = backend_->infer(sample.image);
        for (auto& det : raw) {
            if (det.confidence >= confidence_threshold_) {
                out.detections.push_back(std::move(det));
            }
        }
    }

    const auto t1 = std::chrono::steady_clock::now();
    out.elapsed_ms =
        std::chrono::duration<double, std::milli>(t1 - t0).count();
    return out;
}

void PerceptionPipeline::reset() {
    if (backend_) backend_->reset();
}

const char* PerceptionPipeline::backend_name() const {
    return backend_ ? backend_->name() : "none";
}

}  // namespace dn
