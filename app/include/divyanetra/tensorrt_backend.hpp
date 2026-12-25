#pragma once

#include <string>
#include <vector>

#include "divyanetra/perception.hpp"

namespace dn {

struct TensorRtConfig {
    std::string engine_path;
    double confidence_threshold = 0.5;
    int input_width = 640;
    int input_height = 640;
};

#if DN_HAS_TENSORRT
// Placeholder for Jetson Orin Nano TensorRT runtime backend.
// Guarded by CMake option DN_ENABLE_TENSORRT when headers/libs are present.
class TensorRtBackend final : public InferenceBackend {
public:
    explicit TensorRtBackend(TensorRtConfig cfg);

    const char* name() const override { return "tensorrt_jetson"; }
    std::vector<Detection> infer(const cv::Mat& bgr_frame) override;
    void reset() override {}

private:
    TensorRtConfig cfg_;
};
#endif

}  // namespace dn
