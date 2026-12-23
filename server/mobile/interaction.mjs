function _M0FP12sc9panel__ms(kind, value, waiting) {
  return waiting || (kind === 3 || (kind === 4 || kind === 6 && value < 100)) ? 45000 : 5000;
}
function _M0FP12sc7seconds(left) {
  return left <= -5000 ? -1 : left <= 0 ? 0 : (left + 999 | 0) / 1000 | 0;
}
function _M0FP12sc4math(a, b, subtract) {
  return subtract ? a - b | 0 : a + b | 0;
}
function _M0FP12sc7compare(value, answer) {
  return value < answer ? -1 : value > answer ? 1 : 0;
}
function _M0FP12sc6points(score, value, answer) {
  return value === answer ? score + 1 | 0 : score;
}
function _M0FP12sc6second(elapsed, duration) {
  return elapsed >= (duration / 2 | 0);
}
function _M0FP12sc8strength(elapsed, duration, fade, intensity) {
  if (elapsed < duration) {
    return intensity;
  }
  if (fade <= 0 || elapsed >= (duration + fade | 0)) {
    return 0;
  }
  const peak = intensity > 60 ? 30 : intensity / 2 | 0;
  return (Math.imul(peak, (duration + fade | 0) - elapsed | 0) | 0) / fade | 0;
}
function _M0FP12sc5state(age, duration, gap, started) {
  if (age >= (duration + 12000 | 0)) {
    return 1;
  }
  const limit = started ? 8500 : 5000;
  if (gap > limit) {
    return 2;
  }
  if (started && gap > 1800) {
    return 3;
  }
  return 0;
}
function _M0FP12sc4beat(elapsed, duration, count) {
  if (count < 2 || (count > 6 || (duration < 4000 || elapsed >= duration))) {
    return -1;
  }
  const step = duration / count | 0;
  const idx = elapsed / (step < 3500 ? step : 3500) | 0;
  return idx >= count ? count - 1 | 0 : idx;
}
function _M0FP12sc3cue(elapsed, speaking, first, enabled) {
  return !speaking || !enabled ? 0 : first ? 1 : elapsed >= 12000 ? 2 : 0;
}
export { _M0FP12sc9panel__ms as sc_panel_ms, _M0FP12sc7seconds as sc_seconds, _M0FP12sc4math as sc_math, _M0FP12sc7compare as sc_compare, _M0FP12sc6points as sc_points, _M0FP12sc6second as sc_second, _M0FP12sc8strength as sc_strength, _M0FP12sc5state as sc_state, _M0FP12sc4beat as sc_beat, _M0FP12sc3cue as sc_cue }
