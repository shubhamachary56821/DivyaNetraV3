#include "divyanetra/alerts.hpp"

#include <cstdlib>
#include <utility>

#include "divyanetra/event_store.hpp"

namespace dn {

namespace {

std::string read_env(const std::string& name) {
    if (name.empty()) return {};
    const char* val = std::getenv(name.c_str());
    return val ? std::string(val) : std::string{};
}

}  // namespace

AlertResult DryRunAlertTransport::send_json(const std::string& endpoint,
                                            const std::string& /*bearer_or_token*/,
                                            const std::string& json_body,
                                            bool dry_run) {
    AlertResult res;
    res.endpoint = endpoint;
    res.request_body = json_body;
    res.dry_run = dry_run;
    if (endpoint.empty()) {
        res.ok = false;
        res.error = "Missing endpoint";
        return res;
    }
    res.ok = true;
    res.status_code = dry_run ? 0 : 200;
    return res;
}

TelegramAdapter::TelegramAdapter(TelegramConfig cfg, AlertTransport* transport)
    : cfg_(std::move(cfg)), transport_(transport) {}

nlohmann::json TelegramAdapter::build_payload(const std::string& chat_id,
                                            const AlertMessage& msg) const {
    const std::string sev = normalize_severity(msg.severity);
    std::string text = "[" + sev + "] " + msg.title;
    if (!msg.source.empty() || !msg.event_type.empty()) {
        text += " (" + msg.source + "/" + msg.event_type + ")";
    }
    if (!msg.body.empty()) {
        text += "\n" + msg.body;
    }
    return nlohmann::json{
        {"chat_id", chat_id},
        {"text", text},
        {"disable_web_page_preview", true},
    };
}

AlertResult TelegramAdapter::send(const AlertMessage& msg) const {
    const std::string token = read_env(cfg_.bot_token_env);
    const std::string chat_id = read_env(cfg_.chat_id_env);

    if (!cfg_.dry_run && (token.empty() || chat_id.empty())) {
        return AlertResult{
            false, false, 0,
            "Telegram credentials missing in environment",
            "", ""};
    }

    const std::string endpoint =
        "https://api.telegram.org/bot<REDACTED>/sendMessage";
    const std::string effective_chat =
        chat_id.empty() ? "<DRY_RUN_CHAT_ID>" : chat_id;
    const std::string body = build_payload(effective_chat, msg).dump();

    AlertTransport* t = transport_ ? transport_ : const_cast<DryRunAlertTransport*>(&fallback_transport_);
    AlertResult res = t->send_json(endpoint, token, body, cfg_.dry_run);
    res.dry_run = cfg_.dry_run;
    return res;
}

GitHubIssueAdapter::GitHubIssueAdapter(GitHubConfig cfg, AlertTransport* transport)
    : cfg_(std::move(cfg)), transport_(transport) {}

nlohmann::json GitHubIssueAdapter::build_payload(const AlertMessage& msg) const {
    const std::string sev = normalize_severity(msg.severity);
    std::string body = msg.body;
    if (!msg.payload_json.empty() && msg.payload_json != "{}") {
        body += "\n\n```json\n" + msg.payload_json + "\n```";
    }
    std::vector<std::string> labels = cfg_.labels;
    labels.push_back("severity:" + sev);

    return nlohmann::json{
        {"title", "[" + sev + "] " + msg.title},
        {"body", body},
        {"labels", labels},
    };
}

AlertResult GitHubIssueAdapter::create_issue(const AlertMessage& msg) const {
    if (cfg_.owner.empty() || cfg_.repo.empty()) {
        return AlertResult{
            false, cfg_.dry_run, 0,
            "GitHub owner and repo are required",
            "", ""};
    }
    const std::string token = read_env(cfg_.token_env);
    if (!cfg_.dry_run && token.empty()) {
        return AlertResult{
            false, false, 0,
            "GitHub token missing in environment",
            "", ""};
    }

    const std::string endpoint =
        "https://api.github.com/repos/" + cfg_.owner + "/" + cfg_.repo + "/issues";
    const std::string body = build_payload(msg).dump();

    AlertTransport* t = transport_ ? transport_ : const_cast<DryRunAlertTransport*>(&fallback_transport_);
    AlertResult res = t->send_json(endpoint, token, body, cfg_.dry_run);
    res.dry_run = cfg_.dry_run;
    return res;
}

}  // namespace dn
