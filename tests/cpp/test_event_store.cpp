#include <gtest/gtest.h>

#include "divyanetra/event_store.hpp"
#include "temp_dir.hpp"

TEST(EventStore, NormalizesConfigSeveritiesAndPersistsEvents) {
    TempDir dir;
    dn::EventStore store(dir.path / "events.db");
    store.start_session("ses-1", "MONITORING");

    store.record_event("ses-1", "HIGH", "Perception", "PERSON_DETECTED", "{}");
    store.record_event("ses-1", "MEDIUM", "Sensors", "TEMP_WARN", "{}");
    store.record_event("ses-1", "LOW", "Camera", "HEARTBEAT", "{}");

    EXPECT_EQ(store.count_events("ses-1"), 3u);
    auto recent = store.recent_events(3);
    ASSERT_EQ(recent.size(), 3u);
    EXPECT_EQ(recent[0].severity, "INFO");
    EXPECT_EQ(recent[1].severity, "WARNING");
    EXPECT_EQ(recent[2].severity, "ERROR");

    store.end_session("ses-1", "COMPLETED");
    EXPECT_THROW(dn::normalize_severity("BOGUS"), std::invalid_argument);
}
