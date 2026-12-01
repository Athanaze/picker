import random

import pytest

from fsr_hand.protocol import RawSample
from fsr_hand.timesync import ClockSync, Timeline, Unwrapper

M = 2**32


def test_unwrapper_across_wrap_and_backwards():
    u = Unwrapper()
    assert u.update(M - 2) == (M - 2, None)
    assert u.update(M - 1) == (M - 1, 1)
    assert u.update(3) == (M + 3, 4)
    assert u.update(1) == (1, None)  # went backwards -> restart from the raw value


def _raw(seq, t):
    return RawSample(seq % M, t % M, (1, 2, 3, 4))


def test_timeline_unwraps_seq_and_time_and_counts_drops():
    tl = Timeline()
    seq0, t0 = M - 3, M - 12_000
    out = []
    k_list = [0, 1, 2, 3, 4, 7, 8, 9]  # frames 5 and 6 lost
    for k in k_list:
        out.append(tl.push(_raw(seq0 + k, t0 + 5000 * k), 100.0 + k * 0.005))
    assert [s.seq for s in out] == [seq0 + k for k in k_list]
    assert [s.t_dev_us for s in out] == [t0 + 5000 * k for k in k_list]
    assert [s.dropped for s in out] == [0, 0, 0, 0, 0, 2, 0, 0]
    assert tl.dropped == 2 and tl.frame_period_us == 5000
    assert out[0].restart and not any(s.restart for s in out[1:])


def test_timeline_detects_device_restart():
    tl = Timeline()
    for k in range(10):
        tl.push(_raw(1000 + k, 9_000_000 + 5000 * k), 50 + k * 0.005)
    s = tl.push(_raw(0, 300_000), 51.0)  # rebooted: seq and time start again
    assert s.restart and s.epoch == 1 and s.seq == 0 and tl.restarts == 1
    s2 = tl.push(_raw(1, 305_000), 51.005)
    assert not s2.restart and s2.dropped == 0 and s2.epoch == 1


@pytest.mark.parametrize("period_us", [500, 2000, 5000])
def test_timeline_t_host_never_runs_backwards_at_an_epoch_start(period_us):
    # The first frame of an epoch has no known period (so no "earliest send time" correction); when the next
    # frames arrive in the same USB packet, the second one must still not get an earlier t_host than the first.
    tl = Timeline()
    t0 = 7_000_000
    for epoch_start in (0, 40):
        out = []
        for k in range(30):
            rx = 200.0 + (epoch_start + k // 4 * 4 + 4) * period_us * 1e-6  # 4 frames per packet, after the last
            raw = _raw(epoch_start * 1000 + k, (t0 if epoch_start == 0 else 300_000) + period_us * k)
            out.append(tl.push(raw, rx))
        assert out[0].restart
        th = [s.t_host for s in out]
        assert all(b >= a for a, b in zip(th, th[1:])), th[:4]
        assert all(s.t_host <= s.t_rx for s in out)


def _simulate(duration_s=40.0, rate=200.0, drift_ppm=45.0, offset=1.7e9, base_lat=0.0003,
              jitter=0.002, poll_s=0.001, seed=0, step_at=None, step=0.0):
    """Device frames -> (raw sample, host arrival time, true host time of the centre, elapsed s)."""
    rng = random.Random(seed)
    per = 1.0 / rate
    t_dev0 = 4285.0  # device seconds since boot: the u32 us counter wraps 10 s into the run
    out = []
    last_arrival = 0.0
    k = 0
    while k * per < duration_s:
        c_dev = t_dev0 + (k + 0.5) * per          # centre of the averaging window (device clock)
        end_dev = c_dev + per / 2
        to_host = lambda td: offset + td / (1 + drift_ppm * 1e-6)
        c_host = to_host(c_dev)
        h = to_host(end_dev) + base_lat + rng.expovariate(1 / jitter)
        h = poll_s * (int(h / poll_s) + 1)       # delivered on a USB/scheduler tick, in batches
        if step_at is not None and k * per > step_at:
            h += step
            c_host += step
        h = max(h, last_arrival)
        last_arrival = h
        out.append((_raw(k, int(round(c_dev * 1e6))), h, c_host, k * per))
        k += 1
    return out


def test_clock_sync_offset_and_drift():
    tl = Timeline()
    errs = []
    for raw, h, truth, el in _simulate():
        s = tl.push(raw, h)
        if el > 10.0:  # after 10 s of history
            errs.append(s.t_host - truth)
    errs.sort()
    p50, p99, worst = errs[len(errs) // 2], errs[int(len(errs) * 0.99)], max(abs(e) for e in errs)
    # estimate is late by about the minimum latency (0.3 ms + poll quantisation), never early by much
    assert -0.0005 < p50 < 0.0016, p50
    assert p99 < 0.002 and worst < 0.0025, (p99, worst)
    assert abs(tl.clock.drift_ppm - (-45.0)) < 8.0  # host runs slower than device: negative slope
    assert tl.restarts == 0 and tl.dropped == 0
    assert s.t_dev_us > 2**32  # crossed the u32 wrap


def test_clock_sync_recovers_from_host_clock_step():
    tl = Timeline()
    late = []
    for raw, h, truth, el in _simulate(duration_s=30.0, step_at=12.0, step=+2.0):
        s = tl.push(raw, h)
        if el > 12.0 + 4.0:
            late.append(abs(s.t_host - truth))
    assert tl.clock.steps >= 1
    assert max(late) < 0.003


def test_clock_sync_single_update_is_usable():
    cs = ClockSync()
    cs.update(10.0, 1010.002)
    assert abs(cs.to_host(10.0) - 1010.002) < 1e-9
    cs.update(10.1, 1010.1005)  # lower delay -> lower offset wins
    assert abs(cs.offset - 1000.0005) < 1e-6


# ---- uncalibrated device clocks (CH32X035 board: internal RC, up to ~2 % off) -------------------------

def _run(cs, **sim_kw):
    """Feed a simulated stream; return (timeline, {window: worst |t_host - truth|})."""
    tl = Timeline(cs)
    worst = {}
    for raw, h, truth, el in _simulate(**sim_kw):
        s = tl.push(raw, h)
        k = "0-2s" if el < 2 else "2-5s" if el < 5 else "5-12s" if el < 12 else "12s+"
        worst[k] = max(worst.get(k, 0.0), abs(s.t_host - truth))
    return tl, worst


@pytest.mark.parametrize("drift_ppm", [-20000, -17000, -8000, 8000, 17000, 20000])
def test_ch32_profile_tracks_an_rc_clock_within_seconds(drift_ppm):
    from fsr_hand.boards import CH32X035
    cs = ClockSync(max_drift_ppm=CH32X035.max_drift_ppm, min_bins_for_drift=CH32X035.min_bins_for_drift)
    tl, worst = _run(cs, duration_s=30.0, drift_ppm=drift_ppm)
    assert worst["2-5s"] < 0.005 and worst["5-12s"] < 0.003 and worst["12s+"] < 0.0025, worst
    true_ppm = (1.0 / (1.0 + drift_ppm * 1e-6) - 1.0) * 1e6   # host seconds per device second, minus 1
    assert abs(tl.clock.drift_ppm - true_ppm) < 300, (tl.clock.drift_ppm, true_ppm)
    assert tl.clock.steps == 0 and tl.clock.widened == 0 and tl.restarts == 0


@pytest.mark.parametrize("drift_ppm", [-30000, -17000, 17000, 30000])
def test_default_clamp_widens_itself_for_an_unknown_rc_clocked_board(drift_ppm):
    # nobody told ClockSync about the board (500 ppm crystal clamp): the safety net must find the slope
    cs = ClockSync()
    tl, worst = _run(cs, duration_s=40.0, drift_ppm=drift_ppm)
    assert cs.widened >= 1 and min(50000, 1.8 * abs(drift_ppm)) <= cs.max_drift_ppm <= 50000
    assert worst["12s+"] < 0.0025, worst
    assert cs.steps == 0


def test_without_widening_an_rc_clock_is_mistracked():
    # why the clamp must follow the board: a 1.7 % slow device clock clamped at 500 ppm drifts off
    cs = ClockSync(auto_widen=False)
    tl, worst = _run(cs, duration_s=30.0, drift_ppm=-17000)
    assert worst["12s+"] > 0.1


def test_auto_widen_ignores_latency_noise_and_host_stalls():
    # a crystal board on a busy host: long latency tail plus 1.2 s reader stalls must not open the clamp
    rng = random.Random(7)
    for seed in range(12):
        sim = _simulate(duration_s=45.0, drift_ppm=45.0, jitter=0.01, seed=seed)
        stalls = sorted(rng.uniform(2, 43) for _ in range(rng.randint(1, 5)))
        cs = ClockSync()
        tl = Timeline(cs)
        h0 = sim[0][1]
        for raw, h, truth, el in sim:
            for st in stalls:
                if st <= h - h0 < st + 1.2:
                    h = h0 + st + 1.2
            tl.push(raw, h)
        assert cs.widened == 0 and cs.max_drift_ppm == 500.0, (seed, stalls, cs.fit_drift_ppm)


def test_configure_refits_the_history_at_once():
    cs = ClockSync(auto_widen=False)
    tl = Timeline(cs)
    for raw, h, truth, el in _simulate(duration_s=12.0, drift_ppm=-17000):
        tl.push(raw, h)
    assert abs(cs.drift_ppm) == pytest.approx(500.0)
    cs.configure(max_drift_ppm=30000, min_bins_for_drift=2)
    assert cs.max_drift_ppm == 30000 and cs.drift_ppm == pytest.approx(17294, abs=300)
    tl.reset()  # a reconnect forgets the history, not the clamp
    assert cs.max_drift_ppm == 30000 and cs.min_bins_for_drift == 2


# ---- reader stalls, backlogs, host clock steps, restarts (review of the CH32 clock sync) --------------------

def _profile(board):
    from fsr_hand.boards import CH32X035, RP2040, drift_clamp_ppm
    if board == "ch32x035":  # as FsrHand sets it once INFO announced clock_tolerance_ppm=17000
        return ClockSync(max_drift_ppm=drift_clamp_ppm(CH32X035, 17000), min_bins_for_drift=CH32X035.min_bins_for_drift)
    return ClockSync(max_drift_ppm=RP2040.max_drift_ppm, min_bins_for_drift=RP2040.min_bins_for_drift)


def _run_disturbed(cs, disturb, after, **sim_kw):
    """Feed a stream whose arrival times pass through ``disturb(elapsed, h, h0)``; worst error from ``after`` s."""
    tl = Timeline(cs)
    sim = _simulate(**sim_kw)
    h0 = sim[0][1]
    worst = 0.0
    for raw, h, truth, el in sim:
        h, truth = disturb(el, h, h0, truth)
        s = tl.push(raw, h)
        if el >= after:
            worst = max(worst, abs(s.t_host - truth))
    return tl, worst


def _stall(start_s, length_s):
    def disturb(el, h, h0, truth):
        # Linux keeps the bytes in the tty buffer while the reader is stuck and hands them over in one burst
        if start_s <= h - h0 < start_s + length_s:
            h = h0 + start_s + length_s
        return h, truth
    return disturb


@pytest.mark.parametrize("board,drift_ppm", [("rp2040", 45), ("ch32x035", -17000), ("ch32x035", -12000),
                                             ("ch32x035", 12000), ("ch32x035", 17000)])
@pytest.mark.parametrize("stall_s", [1.1, 1.6, 2.0, 3.0, 5.0])
def test_reader_stall_does_not_spoil_the_clock(board, drift_ppm, stall_s):
    # Review finding: one stalled bin (1.6 s or more) used to wipe the history as a "host clock step" and then
    # tilt the CH32 fit to the clamp: t_host off by 150-335 ms for ~8 s. Now the stalled bins are set aside.
    worst = 0.0
    for seed in range(2):
        cs = _profile(board)
        st = 20.0 + 0.37 * seed
        # measured from 2 s after opening: the late samples of the burst get the right t_host too
        tl, w = _run_disturbed(cs, _stall(st, stall_s), after=2.0, duration_s=40.0, drift_ppm=drift_ppm, seed=seed)
        worst = max(worst, w)
        assert cs.steps == 0 and tl.restarts == 0, (seed, cs.steps)
        assert stall_s < 3.0 or cs.stall_bins >= 1  # >= 3 s always holds a whole bin delayed by > step_s
    assert worst < 0.003, worst


@pytest.mark.parametrize("board,drift_ppm", [("rp2040", 45), ("ch32x035", -17000), ("ch32x035", 17000)])
def test_reader_backlog_that_catches_up_later(board, drift_ppm):
    # the reader falls behind by 2 % for 10 s (up to 200 ms late), then catches up within 0.5 s
    def backlog(el, h, h0, truth):
        x = h - h0
        if 15.0 <= x < 25.0:
            h += 0.02 * (x - 15.0)
        elif 25.0 <= x < 25.5:
            h += 0.2 * (1.0 - (x - 25.0) / 0.5)
        return h, truth

    cs = _profile(board)
    tl, worst = _run_disturbed(cs, backlog, after=2.0, duration_s=45.0, drift_ppm=drift_ppm)
    assert worst < 0.003 and cs.steps == 0, (worst, cs.steps)


@pytest.mark.parametrize("drift_ppm", [-20000, -17000, -12000, -8000, 8000, 12000, 17000, 20000])
def test_ch32_first_two_seconds_follow_the_rc_clock(drift_ppm):
    # Review finding: before two bins had closed, the offset was the oldest minimum: up to 34 ms off at -1.7 %.
    # (The very first samples have no history: their error is their own USB latency, 2 ms mean here.)
    # Until the drift is fitted, the offset may rise by the clock tolerance (1.7 %, half the clamp) per second:
    # a clock beyond the datasheet limit (2 %) is followed a little more loosely.
    limit = 0.004 if abs(drift_ppm) <= 17000 else 0.007
    for seed in range(3):
        tl = Timeline(_profile("ch32x035"))
        worst = {}
        for raw, h, truth, el in _simulate(duration_s=6.0, drift_ppm=drift_ppm, seed=seed):
            s = tl.push(raw, h)
            k = "first 0.1 s" if el < 0.1 else "0.1-2s" if el < 2 else "2-6s"
            worst[k] = max(worst.get(k, 0.0), abs(s.t_host - truth))
        assert worst["0.1-2s"] < limit and worst["2-6s"] < 0.003, (seed, worst)


@pytest.mark.parametrize("board,drift_ppm", [("rp2040", 45), ("ch32x035", -17000), ("ch32x035", 12000)])
@pytest.mark.parametrize("step", [-2.0, -0.1, +2.0])
def test_host_clock_steps_both_ways(board, drift_ppm, step):
    # time.time() can be stepped by NTP or jump over a suspend: the history is dropped, the drift is kept
    def stepped(el, h, h0, truth):
        return (h + step, truth + step) if el >= 20.0 else (h, truth)

    cs = _profile(board)
    after = 20.0 + (4.0 if step > 0 else 1.5)  # forward: two bins at the new level confirm it (stall vs step)
    tl, worst = _run_disturbed(cs, stepped, after=after, duration_s=40.0, drift_ppm=drift_ppm)
    assert cs.steps == 1 and worst < 0.003, (cs.steps, worst)


def test_device_restart_keeps_the_fitted_drift():
    # RATE/OS changes restart seq and t_us: same chip, same clock, so the CH32's 1.7 % drift is kept
    cs = _profile("ch32x035")
    tl = Timeline(cs)
    first = _simulate(duration_s=15.0, drift_ppm=-17000)
    for raw, h, truth, el in first:
        tl.push(raw, h)
    drift = cs.drift_ppm
    assert abs(drift - 17294) < 300
    h_end = first[-1][1]
    worst = 0.0
    for raw, h, truth, el in _simulate(duration_s=5.0, drift_ppm=-17000, offset=h_end + 0.05 - 4285.0 / 0.983):
        s = tl.push(raw, h)
        if el >= 0.05:  # the first few samples after the restart carry their own latency (no history yet)
            worst = max(worst, abs(s.t_host - truth))
    assert tl.restarts == 1 and s.epoch == 1
    assert worst < 0.003, worst
    tl.reset()  # a reconnect may be another board: that forgets the drift
    assert cs.drift_ppm == 0.0 and cs._b_hold is None
