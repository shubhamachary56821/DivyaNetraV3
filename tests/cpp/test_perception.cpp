#include <gtest/gtest.h>

#include <memory>

#include <opencv2/imgproc.hpp>

#include "divyanetra/perception.hpp"

TEST(Perception, FirstFrameEstablishesBaselineWithoutFalsePositive) {
    dn::PerceptionConfig cfg;
    cfg.min_contour_area = 200;
    auto backend = std::make_unique<dn::CpuMotionBackend>(cfg);
    dn::PerceptionPipeline pipeline(std::move(backend), 0.25);

    dn::FrameSample f1;
    f1.sequence = 1;
    f1.image = cv::Mat(240, 320, CV_8UC3, cv::Scalar(20, 20, 20));

    auto r1 = pipeline.analyze(f1);
    EXPECT_EQ(r1.frame_sequence, 1u);
    EXPECT_TRUE(r1.detections.empty());
}

TEST(Perception, DetectsMotionAndRespectsConfidenceThreshold) {
    dn::PerceptionConfig cfg;
    cfg.diff_threshold = 20;
    cfg.min_contour_area = 300;
    auto backend = std::make_unique<dn::CpuMotionBackend>(cfg);
    dn::PerceptionPipeline pipeline(std::move(backend), 0.30);

    dn::FrameSample f1;
    f1.sequence = 1;
    f1.image = cv::Mat(240, 320, CV_8UC3, cv::Scalar(10, 10, 10));
    EXPECT_TRUE(pipeline.analyze(f1).detections.empty());

    dn::FrameSample f2 = f1;
    f2.sequence = 2;
    cv::rectangle(f2.image, cv::Rect(60, 50, 90, 90),
                  cv::Scalar(220, 220, 220), cv::FILLED);

    auto r2 = pipeline.analyze(f2);
    ASSERT_FALSE(r2.detections.empty());
    EXPECT_EQ(r2.detections[0].label, "motion");
    EXPECT_GE(r2.detections[0].confidence, 0.30);
    EXPECT_GT(r2.detections[0].bbox.width, 0);

    pipeline.reset();
    dn::FrameSample f3 = f2;
    f3.sequence = 3;
    EXPECT_TRUE(pipeline.analyze(f3).detections.empty());
}

TEST(Perception, HandlesEmptyFrameSafely) {
    auto backend = std::make_unique<dn::CpuMotionBackend>();
    dn::PerceptionPipeline pipeline(std::move(backend), 0.25);

    dn::FrameSample empty;
    empty.sequence = 9;
    auto res = pipeline.analyze(empty);
    EXPECT_TRUE(res.detections.empty());
    EXPECT_STREQ(res.backend_name.c_str(), "cpu_motion_opencv");
}
