// SPDX-License-Identifier: Apache-2.0
#import <Vision/Vision.h>
#import <CoreML/CoreML.h>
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

// Secondary classification only. Return one allowlisted object, never arbitrary text.
static VNCoreMLModel *detector;

extern "C" int sc_load_objects(const char *path) {
    @autoreleasepool {
        NSURL *source = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path]];
        NSURL *compiled = [MLModel compileModelAtURL:source error:nil];
        if (!compiled) return 0;
        MLModel *model = [MLModel modelWithContentsOfURL:compiled error:nil];
        if (model) detector = [VNCoreMLModel modelForMLModel:model error:nil];
        [[NSFileManager defaultManager] removeItemAtURL:compiled error:nil];
        return detector != nil;
    }
}

static int local_boxes(VNImageRequestHandler *handler, char *out, size_t capacity, bool crop) {
    VNCoreMLRequest *request = [[VNCoreMLRequest alloc] initWithModel:detector];
    if (crop) request.regionOfInterest = CGRectMake(.17,.06,.66,.88);
    request.imageCropAndScaleOption = VNImageCropAndScaleOptionScaleFit;
    if (![handler performRequests:@[request] error:nil]) return -1;
    NSDictionary *labels = @{@"cup":@"杯子", @"bottle":@"瓶子", @"cell phone":@"手机",
        @"wine glass":@"高脚杯", @"book":@"书", @"bowl":@"碗", @"banana":@"香蕉",
        @"apple":@"苹果", @"orange":@"橙子", @"mouse":@"鼠标", @"keyboard":@"键盘",
        @"remote":@"遥控器", @"scissors":@"剪刀", @"toothbrush":@"牙刷",
        @"spoon":@"勺子", @"fork":@"叉子", @"sports ball":@"球", @"clock":@"钟"};
    double best = 0;
    NSString *winner = nil;
    bool centered = false;
    for (VNObservation *raw in request.results) {
        if (![raw isKindOfClass:VNRecognizedObjectObservation.class]) return -1;
        VNRecognizedObjectObservation *box = (VNRecognizedObjectObservation *)raw;
        VNClassificationObservation *top = box.labels.firstObject;
        if (!top || top.confidence < .30) continue;
        NSString *name = labels[top.identifier];
        if (!name) continue;
        CGRect b = box.boundingBox;
        double distance = hypot(CGRectGetMidX(b)-.5,CGRectGetMidY(b)-.5);
        double area = b.size.width*b.size.height;
        if (distance > .38 || area < .012) continue;
        bool central = CGRectContainsPoint(b, CGPointMake(.5,.5)) || distance <= .16;
        double score = top.confidence * sqrt(area) * (1-distance) * (central ? 2 : 1);
        if (score > best) {
            best = score;
            centered = central;
            winner = top.confidence < .55 ? [@"~" stringByAppendingString:name] : name;
        }
    }
    if (!winner) return 0;
    // 2 denotes a detection at the optical center. Crops are concentric.
    return [winner getCString:out maxLength:capacity encoding:NSUTF8StringEncoding] ? (centered ? 2 : 1) : -1;
}

extern "C" int sc_object(const uint8_t *pixels, size_t size, char *out, size_t capacity) {
    if (!pixels || !out || capacity < 32 || (size != 160*120 && size != 320*240)) return -1;
    @autoreleasepool {
        if (@available(macOS 12.0, *)) {
            const size_t width = size == 320*240 ? 320 : 160;
            auto space = CGColorSpaceCreateDeviceGray();
            auto provider = CGDataProviderCreateWithData(nullptr, pixels, size, nullptr);
            auto image = CGImageCreate(width, width*3/4, 8, 8, width, space, kCGImageAlphaNone,
                                       provider, nullptr, false, kCGRenderingIntentDefault);
            CGDataProviderRelease(provider);
            CGColorSpaceRelease(space);
            if (!image) return -1;
            @try {
                VNImageRequestHandler *handler = [[VNImageRequestHandler alloc]
                                                    initWithCGImage:image options:@{}];
                if (detector) {
                    int result = local_boxes(handler,out,capacity,false);
                    return result == 0 ? local_boxes(handler,out,capacity,true) : result;
                }
                NSDictionary *allowed = @{
                    @"apple":@"苹果", @"banana":@"香蕉", @"fruit":@"水果", @"vegetable":@"蔬菜",
                    @"bread":@"面包", @"bottle":@"瓶子", @"cup":@"杯子", @"mug":@"杯子",
                    @"drinking_glass":@"玻璃杯", @"plate":@"盘子", @"bowl":@"碗", @"book":@"书",
                    @"computer_keyboard":@"键盘", @"computer_mouse":@"鼠标", @"headphones":@"耳机",
                    @"computer_monitor":@"显示器", @"laptop":@"笔记本电脑", @"phone":@"电话",
                    @"television":@"电视", @"camera":@"相机", @"clock":@"钟", @"toy":@"玩具",
                    @"bag":@"包", @"ball":@"球", @"chair":@"椅子", @"sofa":@"沙发",
                    @"flower":@"花", @"plant":@"植物", @"cat":@"猫", @"dog":@"狗"
                };
                // Give a held object priority over the room behind it.
                NSString *candidate = nil;
                float best = .30f;
                for (int pass = 0; pass < 3; ++pass) {
                    VNClassifyImageRequest *request = [VNClassifyImageRequest new];
                    if (!pass) request.regionOfInterest = CGRectMake(.26, .18, .48, .64);
                    if (pass == 1) request.regionOfInterest = CGRectMake(.18, .08, .64, .84);
                    if (![handler performRequests:@[request] error:nil]) return -1;
                    int rank = 0;
                    for (VNClassificationObservation *item in request.results) {
                        ++rank;
                        NSString *name = allowed[item.identifier];
                        if (!name) continue;
                        if (item.confidence < .55) {
                            if (rank <= 3 && item.confidence >= best) {
                                best = item.confidence;
                                candidate = name;
                            }
                            continue;
                        }
                        if (![name getCString:out maxLength:capacity encoding:NSUTF8StringEncoding]) return -1;
                        return 1;
                    }
                }
                if (candidate) {
                    // Weak candidates need three matches in Objects.accept.
                    if (![[@"~" stringByAppendingString:candidate] getCString:out maxLength:capacity encoding:NSUTF8StringEncoding]) return -1;
                    return 1;
                }
                return 0;
            } @catch (NSException *) {
                return -1;
            } @finally {
                CGImageRelease(image);
            }
        }
        return -1;
    }
}
