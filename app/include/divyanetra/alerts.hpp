#pragma once

#include <string>
#include <vector>

#include <nlohmann/json.hpp>

namespace dn {

struct AlertMessage {
    std::string title;
    std::string severity = "INFO";
    std::string source = "DivyaNetra";
    std::string event_type = "ALERT";
    std::string body;
    std::string payload_json = "{}";
};

struct AlertResult {
    bool ok = false;
    bool dry_run = true;
    int status_code = 0;
    std::string error;
    std::string endpoint;
    std::string request_body;
};

class AlertTransport {
public:
    virtual ~AlertTransport() = default;
    virtual AlertResult send_json(const std::string& endpoint,
                                  const std::string& bearer_or_token,
                                  const std::string& json_body,
                                  bool dry_run) = 0;
};

// Default offline transport: validates payload and never hits the network.
class DryRunAlertTransport final : public AlertTransport {
public:
    AlertResult send_json(const std::string& endpoint,
                          const std::string& /*bearer_or_token*/,
                          const std::string& json_body,
                          bool dry_run) override;
};

struct TelegramConfig {
    std::string bot_token_env = "DIVYANETRA_TELEGRAM_BOT_TOKEN";
    std::string chat_id_env = "DIVYANETRA_TELEGRAM_CHAT_ID";
    bool dry_run = true;
};

class TelegramAdapter {
public:
    explicit TelegramAdapter(TelegramConfig cfg = {},
                             AlertTransport* transport = nullptr);

    nlohmann::json build_payload(const std::string& chat_id,
                                 const AlertMessage& msg) const;
    AlertResult send(const AlertMessage& msg) const;

private:
    TelegramConfig cfg_;
    DryRunAlertTransport fallback_transport_;
    AlertTransport* transport_;
};

struct GitHubConfig {
    std::string owner;
    std::string repo;
    std::string token_env = "DIVYANETRA_GITHUB_TOKEN";
    std::vector<std::string> labels = {"divyanetra", "alert"};
    bool dry_run = true;
};

class GitHubIssueAdapter {
public:
    explicit GitHubIssueAdapter(GitHubConfig cfg,
                                AlertTransport* transport = nullptr);

    nlohmann::json build_payload(const AlertMessage& msg) const;
    AlertResult create_issue(const AlertMessage& msg) const;

private:
    GitHubConfig cfg_;
    DryRunAlertTransport fallback_transport_;
    AlertTransport* transport_;
};

}  // namespace dn
