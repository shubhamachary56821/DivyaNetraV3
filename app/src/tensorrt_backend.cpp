#include "divyanetra/tensorrt_backend.hpp"

#include <utility>

namespace dn {

#if DN_HAS_TENSORRT
TensorRtBackend::TensorRtBackend(TensorRtConfig cfg)
    : cfg_(std::move(cfg)) {}

std::vector<Detection> TensorRtBackend::infer(const cv::Mat& bgr_frame) {
    (void)bgr_frame;
    // Wire NvInferRuntime deserialization + CUDA stream enqueue on Jetson.
    return {};
}
#endif

}  // namespace dn
