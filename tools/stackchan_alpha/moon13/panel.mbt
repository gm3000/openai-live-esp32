// Kind values follow stackchan::stage::Kind. Only used for visible panels.
pub fn panel_ms(kind : Int, value : Int, waiting : Bool) -> Int {
  if waiting || kind == 3 || kind == 4 || (kind == 6 && value < 100) {
    45000
  } else {
    5000
  }
}

// -1 means dismiss. The clock owner retains millisecond precision across pauses.
pub fn seconds(left : Int) -> Int {
  if left <= -5000 { -1 } else if left <= 0 { 0 } else { (left + 999) / 1000 }
}

pub fn math(a : Int, b : Int, subtract : Bool) -> Int {
  if subtract { a - b } else { a + b }
}

pub fn compare(value : Int, answer : Int) -> Int {
  if value < answer { -1 } else if value > answer { 1 } else { 0 }
}

pub fn points(score : Int, value : Int, answer : Int) -> Int {
  if value == answer { score + 1 } else { score }
}

pub fn second(elapsed : Int, duration : Int) -> Bool {
  elapsed >= duration / 2
}

pub fn strength(elapsed : Int, duration : Int, fade : Int, intensity : Int) -> Int {
  if elapsed < duration { return intensity }
  if fade <= 0 || elapsed >= duration + fade { return 0 }
  let peak = if intensity > 60 { 30 } else { intensity / 2 }
  peak * (duration + fade - elapsed) / fade
}

// Story state is measured from first speech, excluding long gaps.
// 0 = running, 1 = deadline, 2 = silence, 3 = pause.
pub fn state(age : Int, duration : Int, gap : Int, started : Bool) -> Int {
  if age >= duration + 12000 { return 1 }
  let limit = if started { 8500 } else { 5000 }
  if gap > limit { return 2 }
  if started && gap > 1800 { return 3 }
  0
}

pub fn beat(elapsed : Int, duration : Int, count : Int) -> Int {
  if count < 2 || count > 6 || duration < 4000 || elapsed >= duration { return -1 }
  let step = duration / count
  let idx = elapsed / (if step < 3500 { step } else { 3500 })
  if idx >= count { count - 1 } else { idx }
}

// A cue is only a request. The host consumes it once and enforces all interlocks.
pub fn cue(elapsed : Int, speaking : Bool, first : Bool, enabled : Bool) -> Int {
  if !speaking || !enabled { 0 } else if first { 1 } else if elapsed >= 12000 { 2 } else { 0 }
}
