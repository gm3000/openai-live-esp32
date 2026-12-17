"""Run with a synthetic black frame. No camera or network access."""
import time

import vision


def check():
    tracker = vision.Tracker(vision.detect_scene)
    details = vision.Details()
    image = bytes(vision.PIXELS)
    try:
        assert vision.detect_scene(image)[:4] == (0, 0, 0, None)
        for mode in ['hands', 'face']*2:
            start = time.monotonic()
            assert not vision.analyze(image, mode)
            print('Vision blank %s ms=%d' % (mode, 1000*(time.monotonic()-start)))
    finally:
        tracker.close()
        details.close()


if __name__ == '__main__':
    check()
