#include "divyanetra/voice.hpp"

#include <utility>

namespace dn {

VoiceController::VoiceController(VoiceConfig cfg, VoiceBackend* backend)
    : cfg_(std::move(cfg)), backend_(backend) {}

VoiceResult VoiceController::announce(const std::string& text) const {
    if (!cfg_.enabled) {
        return VoiceResult{true, false, "voice disabled"};
    }
    if (text.empty()) {
        return VoiceResult{false, false, "empty utterance"};
    }
    if (backend_ == nullptr) {
        return VoiceResult{false, false, "no voice backend configured"};
    }
    return backend_->speak(text);
}

}  // namespace dn
