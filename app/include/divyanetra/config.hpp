#pragma once
#include <filesystem>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string>

namespace dn {

class ConfigError : public std::runtime_error {
    using std::runtime_error::runtime_error;
};

// Loads and validates settings. An optional override file is merged on top,
// so machine-specific values do not require editing the base file.
class Config {
public:
    static Config load(const std::filesystem::path& base,
                       const std::filesystem::path& override_file = {});

    // Dotted path, e.g. "cameras.camera_a.device_index".
    template <typename T>
    T get(const std::string& path, T fallback) const {
        const nlohmann::json* node = find(path);
        if (node == nullptr) return fallback;
        try {
            return node->get<T>();
        } catch (const nlohmann::json::exception&) {
            throw ConfigError("Wrong type for setting: " + path);
        }
    }

private:
    explicit Config(nlohmann::json data) : data_(std::move(data)) {}
    const nlohmann::json* find(const std::string& path) const;

    nlohmann::json data_;
};

}  // namespace dn
