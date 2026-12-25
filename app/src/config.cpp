#include "divyanetra/config.hpp"

#include <fstream>
#include <sstream>

namespace fs = std::filesystem;
using nlohmann::json;

namespace dn {
namespace {

json read_file(const fs::path& path) {
    std::ifstream in(path);
    if (!in) throw ConfigError("Cannot read config: " + path.string());
    try {
        return json::parse(in);
    } catch (const json::parse_error& e) {
        throw ConfigError("Invalid JSON in " + path.string() + ": " + e.what());
    }
}

void require(bool ok, const std::string& message) {
    if (!ok) throw ConfigError(message);
}

const json& object_at(const json& parent, const char* key) {
    require(parent.is_object() && parent.contains(key) &&
                parent.at(key).is_object(),
            std::string("Missing or invalid section: ") + key);
    return parent.at(key);
}

bool is_true(const json& object, const char* key) {
    return object.contains(key) && object.at(key) == true;
}

void validate(const json& config) {
    require(config.is_object(), "Config root must be an object");
    for (const char* name : {"application", "system", "modes", "cameras",
                             "perception", "voice", "alerts",
                             "severity_actions", "sensors", "storage"}) {
        object_at(config, name);
    }

    const json& app = config.at("application");
    require(is_true(app, "manual_activation"),
            "Manual activation must remain enabled");
    require(app.contains("default_mode") && app.at("default_mode").is_string(),
            "Invalid default mode");
    const std::string mode = app.at("default_mode");
    require(is_true(object_at(config.at("modes"), mode.c_str()), "enabled"),
            "Default mode is disabled: " + mode);

    for (const char* name : {"camera_a", "camera_b"}) {
        const json& cam = object_at(config.at("cameras"), name);
        const std::string label = name;
        require(cam.contains("device_index") &&
                    cam.at("device_index").is_number_integer() &&
                    cam.at("device_index") >= 0,
                "Invalid device index for " + label);
        const json fps = cam.value("fps", json(15));
        require(fps.is_number() && fps >= 1 && fps <= 60,
                "Invalid FPS for " + label);
        for (const char* side : {"width", "height"}) {
            const json value = cam.value(side, json(1));
            require(value.is_number_integer() && value > 0,
                    "Invalid resolution for " + label);
        }
    }

    for (const auto& module : config.at("perception").items()) {
        require(module.value().is_object(),
                "Invalid module: " + module.key());
        for (const char* key : {"confidence", "confidence_threshold"}) {
            if (!module.value().contains(key)) continue;
            const json& value = module.value().at(key);
            require(value.is_number() && value >= 0 && value <= 1,
                    "Confidence out of range: " + module.key());
        }
    }

    for (const char* level : {"INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"}) {
        require(config.at("severity_actions").contains(level),
                std::string("Missing severity level: ") + level);
    }
}

}  // namespace

Config Config::load(const fs::path& base, const fs::path& override_file) {
    json data = read_file(base);
    if (!override_file.empty()) {
        const json patch = read_file(override_file);
        require(patch.is_object(), "Override file must be a JSON object");
        data.merge_patch(patch);
    }
    validate(data);
    return Config(std::move(data));
}

const json* Config::find(const std::string& path) const {
    const json* node = &data_;
    std::istringstream parts(path);
    std::string key;
    while (std::getline(parts, key, '.')) {
        if (!node->is_object() || !node->contains(key)) return nullptr;
        node = &node->at(key);
    }
    return node;
}

}  // namespace dn
