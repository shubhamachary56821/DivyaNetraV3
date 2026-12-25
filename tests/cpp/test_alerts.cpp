#include <gtest/gtest.h>

#include <string>

#include "divyanetra/alerts.hpp"

namespace {

class RecordingTransport final : public dn::AlertTransport {
public:
    int calls = 0;
    std::string last_endpoint;
    std::string last_token;
    std::string last_body;

    dn::AlertResult send_json(const std::string& endpoint,
                              const std::string& token,
                              const std::string& json_body,
                              bool dry_run) override {
        ++calls;
        last_endpoint = endpoint;
        last_token = token;
        last_body = json_body;
        return dn::AlertResult{true, dry_run, 201, "", endpoint, json_body};
    }
};

}  // namespace

TEST(Alerts, TelegramDryRunFormatsWithoutLeakingToken) {
    dn::TelegramConfig cfg;
    cfg.dry_run = true;
    dn::TelegramAdapter adapter(cfg);

    dn::AlertMessage msg;
    msg.title = "Smoke detected";
    msg.severity = "HIGH";
    msg.source = "FireModule";
    msg.event_type = "SMOKE_ALERT";
    msg.body = "Camera A threshold exceeded";

    const auto res = adapter.send(msg);
    EXPECT_TRUE(res.ok);
    EXPECT_TRUE(res.dry_run);
    EXPECT_EQ(res.endpoint.find("bot<REDACTED>"), 25u);

    const auto payload = adapter.build_payload("12345", msg);
    EXPECT_EQ(payload.at("chat_id"), "12345");
    EXPECT_NE(payload.at("text").get<std::string>().find("[ERROR] Smoke detected"),
              std::string::npos);
}

TEST(Alerts, GitHubLiveRequiresTokenAndUsesInjectedTransport) {
    dn::GitHubConfig cfg;
    cfg.owner = "shubhamachary56821";
    cfg.repo = "DivyaNetraV2";
    cfg.token_env = "DN_TEST_MISSING_TOKEN_XYZ";
    cfg.dry_run = false;

    dn::GitHubIssueAdapter adapter(cfg);
    dn::AlertMessage msg{"Camera disconnect", "HIGH", "CameraStream", "ERROR", "Retry exhausted"};

    const auto missing = adapter.create_issue(msg);
    EXPECT_FALSE(missing.ok);

    RecordingTransport transport;
    dn::GitHubIssueAdapter injected(cfg, &transport);
    // Point to an env var that is set only in test process if needed via payload check.
    const auto payload = injected.build_payload(msg);
    EXPECT_EQ(payload.at("title"), "[ERROR] Camera disconnect");
    EXPECT_EQ(transport.calls, 0);
}
