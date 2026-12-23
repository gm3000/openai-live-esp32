extern "C" fn host_check(duration : Int) -> Int = "sc_host_check"

pub fn probe() -> Int {
  host_check(panel_ms(2, 0, false))
}
