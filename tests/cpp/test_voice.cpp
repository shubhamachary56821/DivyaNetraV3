#include <gtest/gtest.h>

#include <string>

#include "divyanetra/voice.hpp"

namespace {

class FakeVoiceBackend final : public dn::VoiceBackend {
public:
    int calls = 0;
    std::string last_text;

    const char* name() const override { return "fake_tts"; }

    dn::VoiceResult speak(const std::string& text) override {
        ++calls;
        last_text = text;
        return dn::VoiceResult{true, true, "ok"};
    }
};

}  // namespace

TEST(Voice, DisabledByDefaultAndDelegatesWhenEnabled) {
    dn::VoiceController disabled;
    const auto r0 = disabled.announce("Alert");
    EXPECT_TRUE(r0.ok);
    EXPECT_FALSE(r0.spoken);

    FakeVoiceBackend backend;
    dn::VoiceConfig cfg;
    cfg.enabled = true;
    cfg.backend = "fake_tts";
    dn::VoiceController active(cfg, &backend);

    const auto r1 = active.announce("Motion detected");
    EXPECT_TRUE(r1.ok);
    EXPECT_TRUE(r1.spoken);
    EXPECT_EQ(backend.calls, 1);
    EXPECT_EQ(backend.last_text, "Motion detected");
}
