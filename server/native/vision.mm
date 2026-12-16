// SPDX-License-Identifier: Apache-2.0
#import <Vision/Vision.h>
#import <CoreGraphics/CoreGraphics.h>
#include <cmath>

// No file, camera access, face embeddings or network I/O on the Mac.
extern "C" int sc_detect(const uint8_t *pixels, size_t size, int *center) {
    if (!pixels || !center || size != 160*120) return -1;
    @autoreleasepool {
        auto space = CGColorSpaceCreateDeviceGray();
        auto provider = CGDataProviderCreateWithData(nullptr, pixels, size, nullptr);
        auto image = CGImageCreate(160, 120, 8, 8, 160, space, kCGImageAlphaNone,
                                   provider, nullptr, false, kCGRenderingIntentDefault);
        CGDataProviderRelease(provider);
        CGColorSpaceRelease(space);
        if (!image) return -1;
        @try {
            VNImageRequestHandler *handler = [[VNImageRequestHandler alloc]
                                               initWithCGImage:image options:@{}];
            VNDetectFaceRectanglesRequest *request = [VNDetectFaceRectanglesRequest new];
            if (![handler performRequests:@[request] error:nil]) return -1;
            if (request.results.count != 1) return request.results.count ? 2 : 0;
            VNFaceObservation *face = request.results.firstObject;
            CGRect b = face.boundingBox;
            if (face.confidence < .72 || b.size.width*320 < 30 || b.size.height*240 < 30)
                return 0;
            // Vision uses normalized coordinates measured from the bottom left.
            center[0] = int(std::floor(CGRectGetMidX(b)*320));
            center[1] = int(std::floor((1-CGRectGetMidY(b))*240));
            return 1;
        } @catch (NSException *) {
            return -1;
        } @finally {
            CGImageRelease(image);
        }
    }
}
