import json

from vision_timing import spans, summary


def test_deploy_gate_needs_fresh_idle_device(tmp_path, monkeypatch):
    import activate_console as deploy
    import metrics
    from datetime import datetime

    # A fractional second can round up during the ISO microsecond round trip.
    now = datetime(2026, 12, 19, 8, 30).timestamp()
    monkeypatch.setattr(deploy.time, 'time', lambda: now)
    rows = []
    monkeypatch.setattr(metrics, 'recent', lambda *_: rows)
    assert not deploy.idle_heartbeat(tmp_path)
    idle = dict(event='sample', busy=0, peer=0, actions=0, tracking=0,
                time=datetime.fromtimestamp(now).isoformat())
    rows.append(idle)
    assert deploy.idle_heartbeat(tmp_path)
    for k in ('busy','peer','actions','tracking'):
        rows.append(dict(idle, **{k: 1}))
        assert not deploy.idle_heartbeat(tmp_path)
    for age, permitted in [(20, True), (21, False), (-1, False)]:
        rows.append(dict(idle, time=datetime.fromtimestamp(now-age).isoformat()))
        assert deploy.idle_heartbeat(tmp_path) is permitted


def test_tracking_timing_does_not_mix_calls_idle_or_reboot():
    def sample(t, n, peer=0, tracking=1):
        return json.dumps(dict(event='sample', uptime_ms=t, peer=peer, tracking=tracking,
                               image_tx_frames=n, image_seal_us=n*3500, image_tcp_us=n*2000,
                               image_send_us=n*6000, image_replies=0))

    data = [sample(100, 10), sample(1100, 15), sample(2100, 17, 1),
            sample(3100, 20, 1), sample(4100, 21, 1, 0), sample(5100, 22),
            sample(100, 0), sample(1100, 4)]
    rows = [row for peer, counts in spans(data) if (row := summary(peer, counts))]
    assert [(r['mode'], r['frames']) for r in rows] == [('local', 5), ('Live', 3), ('local', 4)]
    assert rows[0]['seal_pct_elapsed'] == 1.75
    assert rows[0]['other_send_ms'] == 0.5
    assert rows[0]['wait_ms'] is None


def test_audio_windows_ignore_switches_and_counter_resets():
    import audio_timing
    def sample(t, tracking, rx):
        r = dict.fromkeys(audio_timing.COUNTERS, 0)
        r.update(event='sample', uptime_ms=t, peer=1, tracking=tracking, rx=rx,
                 rtp_jitter_us=2000, vision_pressure=1, worst_rx_gap_ms=90)
        return json.dumps(r)
    rows = list(audio_timing.spans([sample(0,0,3), sample(1000,0,53),
                                    sample(2000,1,104), sample(3000,1,147),
                                    sample(4000,1,1), sample(5000,1,50)]))
    assert [r['rx_per_s'] for r in rows] == [50,43,49]
    assert rows[1]['jitter_peak_sample_ms'] == 2


def test_audio_recovery_counters():
    import audio_timing as a
    r = dict.fromkeys(a.COUNTERS + a.RECOVERY, 0)
    r.update(event='sample', uptime_ms=3, peer=1, tracking=0,
             rtp_jitter_us=1000, vision_pressure=0, worst_rx_gap_ms=90,
             udp_max_gap_ms=85, control_cycle_max_us=10000, reorder_wait_ms=40,
             playout_target_ms=160, plc_frames=3)
    row, = a.spans(map(json.dumps, (r, dict(r, uptime_ms=1003, plc_frames=5, reorder_wait_ms=120))))
    assert row['plc_frames'] == 2 and row['reorder_ms'] == [40,120]


def test_supply_deltas_do_not_cross_schema_or_call_resets():
    import audio_timing as a
    old = dict.fromkeys(a.COUNTERS + a.RECOVERY, 0)
    old.update(event='sample', uptime_ms=1, peer=1, tracking=1, rtp_jitter_us=3000,
               vision_pressure=0, worst_rx_gap_ms=160, udp_max_gap_ms=128,
               control_cycle_max_us=1300, reorder_wait_ms=80, playout_target_ms=240)
    current = dict.fromkeys(a.SUPPLY, 0)
    current.update(old, uptime_ms=2001, supply_max_us=22000, decode_max_us=4000,
                   rx_queue_age_max_us=20000, speaker_write_max_us=28000, last_prime_ms=180,
                   audio_trial=3, trial_steps=0)
    later = dict(current, uptime_ms=4001, supply_over_20ms=2, supply_queued=1,
                 mic_samples=48000, mic_near_full_scale_samples=48,
                 rtp_playout_gaps=3, voiced_samples=24000)
    reset = dict(later, uptime_ms=6001, mic_samples=0)
    encoded = dict(later, uptime_ms=5001, audio_trial=4, trial_steps=0)
    row, = a.spans(map(json.dumps, (old, current, later, encoded, reset)))
    assert row['phase'] == 'capture'
    assert row['seconds'] == 2 and row['supply_call_max_ms'] == 22
    assert row['mic_clip_pct'] == .1 and row['voiced_estimate_s'] == 1
    assert row['playout_gaps_per_s'] == 1.5 and row['supply_queued'] == 1
