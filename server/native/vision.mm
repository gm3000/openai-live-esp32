// SPDX-License-Identifier: Apache-2.0
#import <Vision/Vision.h>
#import <CoreGraphics/CoreGraphics.h>
#include <cmath>

extern "C" int sc_decode_gray(const uint8_t *data, size_t size, uint8_t *out) {
    if (!data || !out || size < 4 || size >= 19200) return 0;
    auto provider = CGDataProviderCreateWithData(nullptr, data, size, nullptr);
    if (!provider) return 0;
    auto image = CGImageCreateWithJPEGDataProvider(provider, nullptr, false, kCGRenderingIntentDefault);
    CGDataProviderRelease(provider);
    if (!image) return 0;
    bool valid = CGImageGetWidth(image)==320 && CGImageGetHeight(image)==240;
    if (valid) {
        auto space = CGColorSpaceCreateDeviceGray();
        auto ctx = CGBitmapContextCreate(out,320,240,8,320,space,kCGImageAlphaNone);
        CGColorSpaceRelease(space);
        valid = ctx != nullptr;
        if (ctx) {
            CGContextDrawImage(ctx,CGRectMake(0,0,320,240),image);
            CGContextRelease(ctx);
        }
    }
    CGImageRelease(image);
    return valid;
}

// No file, camera access, face embeddings or network I/O on the Mac.
static int detect(const uint8_t *pixels, size_t size, int *center, double *pose, double *geometry) {
    if (!pixels || !center || (size != 160*120 && size != 320*240)) return -1;
    @autoreleasepool {
        auto space = CGColorSpaceCreateDeviceGray();
        auto provider = CGDataProviderCreateWithData(nullptr, pixels, size, nullptr);
        const size_t width = size == 320*240 ? 320 : 160;
        auto image = CGImageCreate(width, width*3/4, 8, 8, width, space, kCGImageAlphaNone,
                                   provider, nullptr, false, kCGRenderingIntentDefault);
        CGDataProviderRelease(provider);
        CGColorSpaceRelease(space);
        if (!image) return -1;
        @try {
            VNImageRequestHandler *handler = [[VNImageRequestHandler alloc]
                                               initWithCGImage:image options:@{}];
            VNDetectFaceRectanglesRequest *request = [VNDetectFaceRectanglesRequest new];
            if (@available(macOS 12.0, *)) {
                if (pose && [VNDetectFaceRectanglesRequest.supportedRevisions containsIndex:VNDetectFaceRectanglesRequestRevision3])
                    request.revision = VNDetectFaceRectanglesRequestRevision3;
            }
            if (![handler performRequests:@[request] error:nil]) return -1;
            if (request.results.count != 1) return request.results.count ? 2 : 0;
            VNFaceObservation *face = request.results.firstObject;
            CGRect b = face.boundingBox;
            if (face.confidence < .72 || b.size.width*320 < 30 || b.size.height*240 < 30)
                return 0;
            // Vision uses normalized coordinates measured from the bottom left.
            center[0] = int(std::floor(CGRectGetMidX(b)*320));
            center[1] = int(std::floor((1-CGRectGetMidY(b))*240));
            if (@available(macOS 12.0, *)) {
                if (pose && face.pitch && face.yaw && b.size.width*width >= 24) {
                    pose[0] = face.pitch.doubleValue * 180 / M_PI;
                    pose[1] = face.yaw.doubleValue * 180 / M_PI;
                }
            }
            if (geometry) {
                geometry[0] = std::sqrt(b.size.width*160 * b.size.height*120);
                if (face.roll) geometry[1] = face.roll.doubleValue * 180 / M_PI;
            }
            return 1;
        } @catch (NSException *) {
            return -1;
        } @finally {
            CGImageRelease(image);
        }
    }
}

extern "C" int sc_detect_scene(const uint8_t *pixels, size_t size, int *center, double *pose) {
    return detect(pixels, size, center, pose, pose ? pose+2 : nullptr);
}

extern "C" int sc_detect_pose(const uint8_t *pixels, size_t size, int *center, double *pose) {
    return detect(pixels, size, center, pose, nullptr);
}

extern "C" int sc_detect(const uint8_t *pixels, size_t size, int *center) {
    return sc_detect_pose(pixels, size, center, nullptr);
}

// Optional work on the secondary worker. No image survives the request.
static int hands(VNImageRequestHandler *handler, double *out) API_AVAILABLE(macos(11.0)) {
    VNDetectHumanHandPoseRequest *request = [VNDetectHumanHandPoseRequest new];
    request.maximumHandCount = 2;
    if (![handler performRequests:@[request] error:nil]) return -1;
    VNHumanHandPoseObservationJointName keys[] = {
        VNHumanHandPoseObservationJointNameWrist,
        VNHumanHandPoseObservationJointNameThumbMP, VNHumanHandPoseObservationJointNameThumbIP,
        VNHumanHandPoseObservationJointNameThumbTip,
        VNHumanHandPoseObservationJointNameIndexMCP, VNHumanHandPoseObservationJointNameIndexPIP,
        VNHumanHandPoseObservationJointNameIndexTip,
        VNHumanHandPoseObservationJointNameMiddleMCP, VNHumanHandPoseObservationJointNameMiddlePIP,
        VNHumanHandPoseObservationJointNameMiddleTip,
        VNHumanHandPoseObservationJointNameRingMCP, VNHumanHandPoseObservationJointNameRingPIP,
        VNHumanHandPoseObservationJointNameRingTip,
        VNHumanHandPoseObservationJointNameLittleMCP, VNHumanHandPoseObservationJointNameLittlePIP,
        VNHumanHandPoseObservationJointNameLittleTip
    };
    int n = 0;
    for (VNHumanHandPoseObservation *hand in request.results) {
        if (n == 2) break;
        for (auto key : keys) {
            VNRecognizedPoint *point = [hand recognizedPointForJointName:key error:nil];
            *out++ = point.x * 160;
            *out++ = point.y * 120;
            *out++ = point.confidence;
        }
        ++n;
    }
    return n;
}

static int landmarks(VNImageRequestHandler *handler, double *out, size_t width) {
    VNDetectFaceLandmarksRequest *request = [VNDetectFaceLandmarksRequest new];
    if (![handler performRequests:@[request] error:nil]) return -1;
    if (request.results.count != 1) return 0;
    VNFaceObservation *face = request.results.firstObject;
    if (face.confidence < .72 || face.boundingBox.size.width*width < 36) return 0;
    VNFaceLandmarks2D *m = face.landmarks;
    for (VNFaceLandmarkRegion2D *region in @[
             m.leftEye ?: NSNull.null, m.rightEye ?: NSNull.null,
             m.leftEyebrow ?: NSNull.null, m.rightEyebrow ?: NSNull.null,
             m.outerLips ?: NSNull.null]) {
        if (![region isKindOfClass:VNFaceLandmarkRegion2D.class] || region.pointCount < 2) return 0;
        const CGPoint *points = [region pointsInImageOfSize:CGSizeMake(160,120)];
        if (!points || region.pointCount > 32) return 0;
        *out++ = region.pointCount;
        for (NSUInteger i = 0; i < region.pointCount; ++i) {
            *out++ = points[i].x;
            *out++ = points[i].y;
        }
    }
    return 1;
}

extern "C" int sc_detail(const uint8_t *pixels, size_t size, int mode, double *out, size_t capacity) {
    if (!pixels || !out || (size != 160*120 && size != 320*240) || capacity < 325) return -1;
    @autoreleasepool {
        auto space = CGColorSpaceCreateDeviceGray();
        auto provider = CGDataProviderCreateWithData(nullptr, pixels, size, nullptr);
        const size_t width = size == 320*240 ? 320 : 160;
        auto image = CGImageCreate(width, width*3/4, 8, 8, width, space, kCGImageAlphaNone,
                                   provider, nullptr, false, kCGRenderingIntentDefault);
        CGDataProviderRelease(provider);
        CGColorSpaceRelease(space);
        if (!image) return -1;
        @try {
            VNImageRequestHandler *handler = [[VNImageRequestHandler alloc]
                                                initWithCGImage:image options:@{}];
            if (mode == 1) return landmarks(handler, out, width);
            if (@available(macOS 11.0, *)) return hands(handler, out);
            return -1;
        } @catch (NSException *) {
            return -1;
        } @finally {
            CGImageRelease(image);
        }
    }
}
