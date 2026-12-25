#pragma once

#include <string>

namespace dn {

struct VoiceConfig {
    bool enabled = false;
    std::string wake_word = "divyanetra";
    std::string backend = "none";
};

struct VoiceResult {
    bool ok = false;
    bool spoken = false;
    std::string message;
};

class VoiceBackend {
public:
    virtual ~VoiceBackend() = default;
    virtual const char* name() const = 0;
    virtual VoiceResult speak(const std::string& text) = 0;
};

class VoiceController {
public:
    explicit VoiceController(VoiceConfig cfg = {}, VoiceBackend* backend = nullptr);

    bool enabled() const { return cfg_.enabled; }
    const VoiceConfig& config() const { return cfg_; }
    VoiceResult announce(const std::string& text) const;

private:
    VoiceConfig cfg_;
    VoiceBackend* backend_ = nullptr;
};

}  // namespace dn
