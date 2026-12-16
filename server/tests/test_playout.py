from collections import deque
from playout import FRAME, SILENCE, Playout
import pytest


def voice(i):
    return (1000+i).to_bytes(2, 'little') * (FRAME//2)


def simulate(gap, paced):
    """Hold packets for gap ms, then release them together, with no packet loss."""
    playout = Playout()
    queue = deque()
    sent, played = [], []
    drops = stalls = peak = 0
    tick = None
    for ms in range(0, 8100, 4):
        if ms % 20 == 0 and ms < 6000:
            sent.append(voice(ms//20))
        arriving = []
        if not 1000 <= ms < 1000+gap:
            arriving, sent = sent, []
        if paced and (ms < 6000 or playout.frames):
            playout.feed(b''.join(arriving), ms/1000)
            frame = playout.take(ms/1000)
            arriving = [] if frame is None else [frame]
        for frame in arriving:
            if len(queue) == 32:
                drops += 1
            else:
                queue.append(frame)
        peak = max(peak, len(queue))
        if tick is None and len(queue) >= 12:
            tick = ms
        if tick is not None and ms >= tick:
            if queue:
                frame = queue.popleft()
                if frame != SILENCE:
                    played.append(frame)
                tick += 20
            elif ms >= tick+80 and ms < 6000:
                stalls += 1
                tick = None
    return drops, stalls, peak, played, playout


@pytest.mark.parametrize('gap', [0, 100, 200, 400, 694, 771])
def test_network_burst(gap):
    drops, stalls, peak, frames, p = simulate(gap, True)
    assert not drops and not stalls and peak < 20 and p.drop == 0
    assert frames == [voice(i) for i in range(300)]
    if gap <= 694:
        assert not p.pad
    if gap == 771:
        assert p.pad > 0
        assert simulate(gap, False)[0] > 0


def test_partial_pcm_and_sustained_quiet():
    p = Playout()
    data = voice(1) + SILENCE*25 + voice(2)
    for i in range(0, len(data), 257):
        p.feed(data[i:i+257], 0)
    start = p.RESERVE*p.TICK
    assert p.take(start-.001) is None
    sent = [p.take(start+i*.021) for i in range(27)]
    assert b''.join(sent) == data
    assert not p.pad and not p.drop


def test_overload_bounded():
    p = Playout()
    p.feed(b''.join(map(voice, range(p.LIMIT+20))), 0)
    start = p.RESERVE*p.TICK
    assert p.drop == 20 and p.take(start) == voice(20)
    assert p.take(start+.001) is None
    assert p.take(2) == voice(21)
    assert p.take(2) is None


@pytest.mark.parametrize('gap', [200, 460, 620])
def test_repeated_gaps_keep_clock(gap):
    # Non-aligned polls, unlike the ideal 4 ms clock in simulate().
    import random
    rng = random.Random(1)
    p = Playout()
    now = offered = delivered = 0
    while now < 120000:
        if now < 3000 or now % 3000 >= gap:
            while offered*20 <= now:
                offered += 1
                p.feed(SILENCE, now/1000)
        if p.take(now/1000) is not None:
            delivered += 1
        now += rng.randint(3, 7)
    assert p.drop == 0
    assert p.pad == 0
    assert abs(offered - delivered - p.RESERVE) <= 1


def test_counting_keeps_every_pause_under_tracking_jitter():
    # Ordered PCM after RTP reassembly. A 20 ms voice marker per
    # syllable, including low-amplitude (but non-zero) inter-word frames.
    p = Playout()
    frames = [voice(i) if i % 24 < 8 else bytes([i % 60, 0])*480 for i in range(1100)]
    played = []
    incoming = []
    for ms in range(0, 23000, 4):
        if ms % 20 == 0 and ms//20 < len(frames):
            incoming.append(frames[ms//20])
        if not any(start <= ms < start+gap for start,gap in
                   [(1800,231),(3400,278),(8300,397),(12100,452),(16700,694)]):
            p.feed(b''.join(incoming),ms/1000)
            incoming.clear()
        frame = p.take(ms/1000)
        if frame is not None:
            played.append(frame)
        if len(played) == len(frames):
            break
    assert played == frames
    assert not p.pad and not p.drop and not p.resets


def test_interrupt_preserves_next_onset_and_deduplicates_deltas():
    p = Playout()
    p.feed(voice(1)*15 + SILENCE*10 + voice(2)*3, 0)
    assert p.take(.561) == voice(1)
    assert p.user_speech(.57) == 16
    assert list(p.frames) == [SILENCE]*8 + [voice(2)]*3
    for i in range(8):
        assert p.take(.582+i*.020) == SILENCE
    assert p.take(.742) == voice(2)
    assert not p.user_speech(.75)
    assert p.take(.762) == voice(2)


def test_interrupt_does_not_cut_first_reply_when_idle():
    p = Playout()
    p.feed(SILENCE*2 + voice(3)*10, 0)
    assert not p.user_speech(.1)
    assert p.take(.561) == SILENCE
    assert not p.user_speech(.562)
    assert len(p.frames) == 11


def test_interrupt_no_old_replay_and_refill_after_quiet():
    p = Playout()
    p.feed(voice(1)*28, 0)
    assert p.take(.561) == voice(1)
    assert p.user_speech(.57) == 27
    played = []
    for i in range(1,120):
        now = .561 + i*.020
        p.feed(voice(2) if 12 <= i < 19 else SILENCE, now)
        played.append(p.take(now))
    assert voice(1) not in played
    assert played.count(voice(2)) == 7
    assert not p.fast and p.refill == 27
    assert not p.pad and not p.drop


def test_ordinary_turn_after_pause_keeps_reserve():
    p = Playout()
    p.feed(voice(1)+SILENCE*25+voice(2)*10,0)
    for i in range(23):
        p.take(.561+i*.02)
    assert not p.user_speech(1.02)
    assert not p.fast and p.removed == 0
