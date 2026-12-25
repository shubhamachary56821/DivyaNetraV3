#include <gtest/gtest.h>

#include <fstream>

#include "divyanetra/environment.hpp"
#include "temp_dir.hpp"

namespace fs = std::filesystem;
using dn::HostClass;

TEST(Environment, ClassifiesHosts) {
    EXPECT_EQ(dn::classify("zorin ubuntu debian", "x86_64", false),
              HostClass::DevelopmentHost);
    EXPECT_EQ(dn::classify("ubuntu debian", "aarch64", true),
              HostClass::JetsonTarget);
    EXPECT_EQ(dn::classify("debian ", "aarch64", false),
              HostClass::OtherLinux);
    EXPECT_EQ(dn::classify("fedora ", "x86_64", false),
              HostClass::Unsupported);
}

TEST(Environment, ReadsFakeSystemFiles) {
    TempDir dir;
    fs::create_directories(dir.path / "etc");
    fs::create_directories(dir.path / "proc");
    fs::create_directories(dir.path / "dev");
    std::ofstream(dir.path / "etc/os-release")
        << "PRETTY_NAME=\"Test OS\"\nID=ubuntu\n";
    std::ofstream(dir.path / "etc/nv_tegra_release") << "R36\n";
    std::ofstream(dir.path / "proc/meminfo")
        << "MemTotal: 8192000 kB\nMemAvailable: 4096000 kB\n";
    std::ofstream(dir.path / "dev/video0") << "";
    std::ofstream(dir.path / "dev/videoX") << "";

    const auto env = dn::detect_environment(dir.path, dir.path);
    EXPECT_EQ(env.os_name, "Test OS");
    EXPECT_EQ(env.ram_total_mb, 8000u);
    EXPECT_EQ(env.ram_available_mb, 4000u);
    EXPECT_TRUE(env.jetson);
    ASSERT_EQ(env.video_devices.size(), 1u);
    EXPECT_EQ(env.video_devices[0], "/dev/video0");
}

TEST(Environment, MissingFilesDoNotCrash) {
    TempDir dir;
    const auto env = dn::detect_environment(dir.path, dir.path);
    EXPECT_EQ(env.os_name, "unknown");
    EXPECT_EQ(env.host, HostClass::Unsupported);
}
