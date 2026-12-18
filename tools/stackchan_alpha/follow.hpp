// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "../../examples/stackchan/main/TrackingPolicy.hpp"

namespace alpha_vision {
// Only the official build's head-follow yaw is reversed. Keep display
// coordinates, pitch, model poses and the original hybrid app independent.
constexpr stackchan::tracking::Offset head_step(stackchan::tracking::Offset step) {
    return {-step.x, step.y};
}
}
