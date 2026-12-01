"""Counter unwrapping and device -> host clock mapping.

Device timestamps (``t_us``) are jitter-free (computed from the timer-paced
ADC), but in device time and only 32 bits wide (they wrap every 71.6 minutes).
Their scale is only as good as the board's clock: tens of ppm on the RP2040
board (crystal), up to about 2 % on the CH32X035 board (internal RC oscillator,
no crystal). This module

* unwraps ``seq`` and ``t_us`` to unbounded integers, counts dropped frames
  from ``seq`` gaps and detects device restarts;
* estimates the device -> host clock mapping. USB delivery only ever *adds*
  delay, so the lower envelope of ``host_rx_time - device_time`` is the best
  offset estimate. We keep the minimum per 1 s bin over a sliding window and
  fit a line through the bin minima, which also tracks the drift between the
  two clocks (crystal: 10-50 ppm; CH32X035 HSI: up to ~20000 ppm).

Extra delay can only push a bin *up*. A reader that stalls (the kernel holds
the data and hands it over in one burst) or falls behind therefore leaves bins
above the line, never below it, and :class:`ClockSync` keeps them out of the
fit: a bin more than ``step_s`` above the line waits aside and is dropped as
soon as a later bin is back on the line; it only counts as a host clock step
once ``step_confirm_bins`` bins in a row sit at the same new level. Bins that
are only a little above it are rejected by a robust fit (repeated-median slope,
then the bins near the lower envelope). A bin far *below* the line cannot come
from delay, so it means the host clock stepped back (or the line was wrong)
and the history is dropped at once. After a step the fitted drift is kept until
enough new bins exist.

The fitted drift is clamped to ``max_drift_ppm`` so that latency noise cannot
tilt the line. The clamp depends on the board (500 ppm for a crystal, 30000 ppm
for the CH32X035, see :mod:`fsr_hand.boards`; :class:`fsr_hand.FsrHand` sets
it from the USB ID, the banner and INFO). As a safety net for an unknown board,
``auto_widen`` raises the clamp when the bin minima show a clean, consistent
slope beyond it (never above ``widen_limit_ppm``); random latency spikes do not
qualify, because they leave large residuals around the fitted line.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, List, Optional, Sequence, Tuple

from .protocol import FULL_SCALE, RawSample

WRAP = 1 << 32
HALF = 1 << 31


class Unwrapper:
    """Extends a wrapping unsigned counter. ``update`` returns (value, delta).

    delta is None for the first value and for a backwards step (counter reset
    or stale data); in that case the unwrapper restarts from the new value.
    """

    def __init__(self, bits: int = 32) -> None:
        self.mod = 1 << bits
        self.half = self.mod >> 1
        self.last_raw: Optional[int] = None
        self.value = 0

    def reset(self) -> None:
        self.last_raw = None

    def update(self, raw: int) -> Tuple[int, Optional[int]]:
        if self.last_raw is None:
            self.last_raw = raw
            self.value = raw
            return self.value, None
        d = (raw - self.last_raw) % self.mod
        self.last_raw = raw
        if d >= self.half:  # went backwards
            self.value = raw
            return self.value, None
        self.value += d
        return self.value, d


def _median(xs: Sequence[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


Point = Tuple[float, float]  # (device time of the bin minimum, minimum offset host - device)


class ClockSync:
    """Estimate host_time = device_time + offset(device_time).

    ``update(t_dev, t_host)`` with a pair per received sample, where t_host is
    the host time when the sample arrived and t_dev the earliest time the
    device could have sent it. ``to_host(t_dev)`` maps any device time.

    Parameters
    ----------
    window_s : history used for the fit (device seconds).
    bin_s : the minimum offset is taken per bin of this length.
    min_bins_for_drift : with fewer closed bins only a constant offset is used.
        Meanwhile the offset is the lowest one of the last ``startup_window_s``,
        but no higher than half the clamp (about the clock tolerance) allows
        since the earlier bins.
    max_drift_ppm : larger fitted drifts are treated as noise (clamped). Use
        :meth:`configure` to change it later (e.g. once the board is known).
    step_s : a bin more than this below the line means the host clock stepped
        back (NTP, suspend): the history is dropped. A bin more than this above
        it is set aside (reader stall or backlog); ``step_confirm_bins`` such
        bins in a row at the same level (within half a bin) are a forward step.
    back_step_s : the smaller limit below the line once the drift is well known
        (``hold_bins`` bins, not clamped): no delay can put a bin there.
    outlier_s : bins closer than this to the lower envelope are never rejected
        by the robust fit (more if the bins scatter more).
    hold_bins : after a step (and after ``reset(keep_drift=True)``), the drift
        fitted before it is used until this many new bins exist: the clocks did
        not change, only the host's reading. A second step during that time
        drops the held drift.
    auto_widen : raise ``max_drift_ppm`` (up to ``widen_limit_ppm``) when at
        least ``widen_min_bins`` bins spanning ``widen_min_span_s`` show a
        consistent slope beyond the clamp: the excess, times the span, must
        exceed both ``widen_min_excess_s`` and 6x the RMS residual of the bins.
    """

    def __init__(self, window_s: float = 30.0, bin_s: float = 1.0, min_bins_for_drift: int = 5,
                 max_drift_ppm: float = 500.0, step_s: float = 0.25, auto_widen: bool = True,
                 widen_limit_ppm: float = 50000.0, widen_min_bins: int = 6, widen_min_span_s: float = 5.0,
                 widen_min_excess_s: float = 0.005, outlier_s: float = 0.003, step_confirm_bins: int = 2,
                 hold_bins: int = 5, startup_window_s: float = 0.2, back_step_s: float = 0.02) -> None:
        self.window_s = window_s
        self.bin_s = bin_s
        self.min_bins_for_drift = min_bins_for_drift
        self.max_drift = max_drift_ppm * 1e-6
        self.step_s = step_s
        self.back_step_s = back_step_s
        self.auto_widen = auto_widen
        self.widen_limit = widen_limit_ppm * 1e-6
        self.widen_min_bins = widen_min_bins
        self.widen_min_span_s = widen_min_span_s
        self.widen_min_excess_s = widen_min_excess_s
        self.outlier_s = outlier_s
        self.step_confirm_bins = max(1, step_confirm_bins)
        self.hold_bins = hold_bins
        self.startup_window_s = startup_window_s
        self.widened = 0  # how often auto_widen raised the clamp (kept across reset())
        self.reset()

    def reset(self, keep_drift: bool = False) -> None:
        """Forget the history (the clamp settings are kept).

        ``keep_drift``: the same device restarted its timeline (RATE/OS change, sampler restart): its clock
        did not change, so a well-fitted drift is used until ``hold_bins`` new bins exist.
        """
        hold = None
        if keep_drift and getattr(self, "_b_trusted", False):
            hold = self._b_hold if self._b_hold is not None else self._b
        self._bins: Deque[Point] = deque()  # closed bins in the fit window: (t_dev at min, min offset)
        self._pending: List[Tuple[float, float, float]] = []  # bins far above the line: (t, o, residual)
        self._recent: Deque[Point] = deque()  # startup only: ascending minima of the last startup_window_s
        self._cur_bin: Optional[int] = None
        self._cur: Optional[Point] = None  # open bin
        self._t_last = 0.0
        self._b = hold or 0.0  # drift (s/s) in use
        self._b_fit = self._b  # the fitted drift before clamping
        self._b_trusted = hold is not None  # _b fitted from hold_bins+ bins, not clamped (or held): worth keeping
        self._b_hold: Optional[float] = hold  # drift carried across a step or a device restart
        self._mt = 0.0       # reference time of the line
        self._a_closed = math.inf  # lowest intercept (at _mt) over the bins in the fit
        self._a_mt = 0.0     # current intercept at _mt (closed bins and the open bin)
        self.n_updates = 0
        self.steps = 0
        self.stall_bins = 0     # bins set aside as reader stalls / backlog and dropped
        self.rejected_bins = 0  # bins in the window that the last fit left out (a little above the line)

    def configure(self, max_drift_ppm: Optional[float] = None, min_bins_for_drift: Optional[int] = None) -> None:
        """Change the clamp and/or the bins needed for a drift fit; the current history is refitted."""
        if max_drift_ppm is not None:
            self.max_drift = max_drift_ppm * 1e-6
        if min_bins_for_drift is not None:
            self.min_bins_for_drift = min_bins_for_drift
        if self._bins:
            self._refit()
        self._update_intercept()

    @property
    def max_drift_ppm(self) -> float:
        return round(self.max_drift * 1e6, 6)

    @property
    def ready(self) -> bool:
        return self.n_updates > 0

    @property
    def drift_ppm(self) -> float:
        """Drift in use (host - device clock rate, ppm), after clamping."""
        return self._b * 1e6

    @property
    def fit_drift_ppm(self) -> float:
        """Drift of the last fit before clamping (diagnostics)."""
        return self._b_fit * 1e6

    def offset_at(self, t_dev: float) -> float:
        return self._a_mt + self._b * (t_dev - self._mt)

    @property
    def offset(self) -> float:
        """Offset host - device (s) at the newest device time seen."""
        return self.offset_at(self._cur[0]) if self._cur else 0.0

    def to_host(self, t_dev: float) -> float:
        return t_dev + self.offset_at(t_dev)

    @property
    def _startup(self) -> bool:
        """No drift known yet: too few bins and none carried across a step."""
        return self._b_hold is None and len(self._bins) < self.min_bins_for_drift

    def update(self, t_dev: float, t_host: float) -> None:
        o = t_host - t_dev
        b = math.floor(t_dev / self.bin_s)
        if self._cur_bin is None or b != self._cur_bin:
            if self._cur is not None:
                self._close_bin()
            self._cur_bin, self._cur = b, (t_dev, o)
        elif o < self._cur[1]:
            self._cur = (t_dev, o)
        self._t_last = t_dev
        if self._startup:
            rec = self._recent
            while rec and rec[-1][1] >= o:
                rec.pop()
            rec.append((t_dev, o))
            while rec[0][0] < t_dev - self.startup_window_s:
                rec.popleft()
        self.n_updates += 1
        self._update_intercept()

    def _update_intercept(self) -> None:
        if self._cur is None:
            return
        t_c, o_c = self._cur
        if self._startup:
            # Drift unknown, so the line is flat. The lowest offset of the last moment follows a fast or slow
            # clock; but the offset cannot have risen faster than the clock tolerance (half the clamp) since
            # an earlier minimum, which caps what a stalled reader's late samples can do.
            t, d = self._t_last, 0.5 * self.max_drift
            a = self._recent[0][1] if self._recent else o_c
            a = min(a, o_c + d * abs(t - t_c))
            for t_b, o_b in self._bins:
                a = min(a, o_b + d * abs(t - t_b))
            self._a_mt = a
            return
        self._a_mt = min(self._a_closed, o_c - self._b * (t_c - self._mt))

    def _close_bin(self) -> None:
        t, o = self._cur
        if not self._bins:
            self._accept(t, o)
            return
        r = o - (self._a_closed + self._b * (t - self._mt))  # against the closed bins only
        if r < -(min(self.step_s, self.back_step_s) if self._b_trusted else self.step_s):
            # below the line: no delay can do that, so the host clock went back (or the history was wrong)
            self._step([(t, o)])
        elif r > self.step_s:
            # far above: a stalled or backlogged reader, unless the next bins confirm a new level
            if self._pending and abs(r - self._pending[-1][2]) > 0.5 * self.bin_s:
                self.stall_bins += len(self._pending)  # a stall: its bins fall by ~1 s per s
                self._pending = []
            self._pending.append((t, o, r))
            if len(self._pending) >= self.step_confirm_bins:
                self._step([(pt, po) for pt, po, _ in self._pending])
        else:
            if self._pending:
                self.stall_bins += len(self._pending)
                self._pending = []
            self._accept(t, o)

    def _accept(self, t: float, o: float) -> None:
        self._bins.append((t, o))
        while self._bins and t - self._bins[0][0] > self.window_s:
            self._bins.popleft()
        self._refit()

    def _step(self, new_bins: List[Point]) -> None:
        if self._b_hold is not None:
            self._b_hold = None  # another step while a held drift was in use: it does not fit, start afresh
        elif self._b_trusted:
            self._b_hold = self._b
        self._bins.clear()
        self._pending = []
        self._recent.clear()
        self.steps += 1
        self._bins.extend(new_bins)
        self._refit()

    def _refit(self) -> None:
        pts = list(self._bins)
        n = len(pts)
        self.rejected_bins = 0
        if self._b_hold is not None and n < max(self.min_bins_for_drift, self.hold_bins):
            use, b, trusted = pts, self._b_hold, True
            self._b_fit = b
        elif n >= self.min_bins_for_drift and n >= 2:
            self._b_hold = None
            use = self._inliers(pts) if n >= 3 else pts
            self.rejected_bins = n - len(use)
            m = len(use)
            mt = sum(t for t, _ in use) / m
            mo = sum(o for _, o in use) / m
            stt = sum((t - mt) ** 2 for t, _ in use)
            b = sum((t - mt) * (o - mo) for t, o in use) / stt if stt > 0 else 0.0
            self._b_fit = b
            if abs(b) > self.max_drift and self.auto_widen:
                self._maybe_widen(use, b, mt, mo)
            trusted = abs(b) <= self.max_drift and m >= self.hold_bins
            b = max(-self.max_drift, min(self.max_drift, b))
        else:
            if n >= self.min_bins_for_drift:  # a single bin cannot give a drift
                self._b_hold = None
            use, b, trusted = pts, 0.0, False
            self._b_fit = 0.0
        self._b, self._b_trusted = b, trusted
        self._mt = sum(t for t, _ in use) / len(use)
        # lower envelope: the line with slope b that touches the lowest bin minimum in the fit
        self._a_closed = min(o - b * (t - self._mt) for t, o in use)
        if not self._startup:
            self._recent.clear()

    def _inliers(self, pts: List[Point]) -> List[Point]:
        """The bins near the lower envelope of a robust line (repeated-median slope, Siegel 1982).

        A stall or backlog that delays a whole bin by less than ``step_s`` lifts that bin; least squares
        would tilt towards it, the repeated median does not as long as most bins are clean.
        """
        meds = []
        for i, (ti, oi) in enumerate(pts):
            s = [(oj - oi) / (tj - ti) for j, (tj, oj) in enumerate(pts) if j != i and tj != ti]
            if s:
                meds.append(_median(s))
        if not meds:
            return pts
        b = _median(meds)
        mt = sum(t for t, _ in pts) / len(pts)
        e = [o - b * (t - mt) for t, o in pts]
        lo, c = min(e), _median(e)
        mad = _median([abs(x - c) for x in e])
        tau = max(self.outlier_s, (c - lo) + 4.0 * 1.4826 * mad)  # keeps at least the lower half
        use = [p for p, x in zip(pts, e) if x - lo <= tau]
        return use if len(use) >= 2 else pts

    def _maybe_widen(self, pts: List[Point], b: float, mt: float, mo: float) -> None:
        n = len(pts)
        span = pts[-1][0] - pts[0][0]
        if n < max(3, self.widen_min_bins) or span < self.widen_min_span_s or self.max_drift >= self.widen_limit:
            return
        rms = math.sqrt(sum((o - mo - b * (t - mt)) ** 2 for t, o in pts) / (n - 2))
        excess = (abs(b) - self.max_drift) * span
        if excess > max(self.widen_min_excess_s, 6.0 * rms):
            self.max_drift = min(self.widen_limit, max(self.max_drift, 2.0 * abs(b)))
            self.widened += 1


@dataclass(frozen=True)
class Sample:
    """One decoded FSR frame.

    values : raw 0..65520 per finger (F1..F4); 65520 = pin at the supply.
    seq, t_dev_us : unwrapped frame counter and device time (us) of the
        centre of the averaging window.
    t_host : estimated host time (s, same clock as the reader's ``clock``)
        of that instant; late by roughly the minimum USB latency (< ~1 ms).
    t_rx : host time the bytes were read.
    dropped : frames lost right before this one (seq gap), 0 normally.
    restart : first sample after a device restart / re-sync of the timeline.
    """

    seq: int
    t_dev_us: int
    values: Tuple[int, int, int, int]
    t_host: float
    t_rx: float
    dropped: int = 0
    flags: int = 0
    binary: bool = False
    restart: bool = False
    epoch: int = 0

    @property
    def ratio(self) -> Tuple[float, ...]:
        """Pin voltage / supply voltage per channel (0..1)."""
        return tuple(v / FULL_SCALE for v in self.values)


@dataclass
class Timeline:
    """Turns RawSamples into Samples: unwrap, count drops, map to host time."""

    clock: ClockSync = field(default_factory=ClockSync)
    max_gap_frames: int = 1 << 20  # larger forward jumps are treated as a restart

    def __post_init__(self) -> None:
        self._seq = Unwrapper()
        self._t = Unwrapper()
        self.epoch = 0
        self.total = 0
        self.dropped = 0
        self.restarts = 0
        self._dt_us: Optional[int] = None
        self._need_restart_flag = False
        self._epoch_t0_host: Optional[float] = None  # t_host of the epoch's first sample, while later ones trail it

    def reset(self) -> None:
        """Forget history (call after reconnecting)."""
        self._seq.reset()
        self._t.reset()
        self.clock.reset()
        self._dt_us = None
        self._need_restart_flag = True

    @property
    def frame_period_us(self) -> Optional[int]:
        return self._dt_us

    def push(self, raw: RawSample, t_rx: float) -> Sample:
        seq, dseq = self._seq.update(raw.seq)
        t, dt = self._t.update(raw.t_us)
        restart = self._need_restart_flag
        self._need_restart_flag = False
        dropped = 0
        if dseq is not None and dt is not None and dseq <= self.max_gap_frames and dseq > 0:
            dropped = dseq - 1
            per = dt // dseq
            if per > 0:
                self._dt_us = per
        else:
            # first sample, reconnect, backwards step or absurd gap: new epoch
            if self.total > 0:
                self.restarts += 1
                self.epoch += 1
                # same device (a reconnect has already reset everything): its clock rate did not change
                self.clock.reset(keep_drift=True)
                self._seq.reset()
                self._t.reset()
                seq, _ = self._seq.update(raw.seq)
                t, _ = self._t.update(raw.t_us)
                self._dt_us = None
            restart = True
        self.total += 1
        self.dropped += dropped
        # earliest send time = end of the averaging window = centre + period/2
        half = (self._dt_us or 0) / 2
        self.clock.update((t + half) * 1e-6, t_rx)
        t_host = self.clock.to_host(t * 1e-6)
        if restart:
            self._epoch_t0_host = t_host
        elif self._epoch_t0_host is not None:
            # The epoch's first sample had no known period, so no "earliest send time" correction: its t_host can
            # be up to half a period late, i.e. after the next samples' (several frames in one USB packet). Keep
            # t_host in order: the samples that would come out earlier get the first one's time (same error).
            if t_host < self._epoch_t0_host:
                t_host = self._epoch_t0_host
            else:
                self._epoch_t0_host = None
        return Sample(seq=seq, t_dev_us=t, values=raw.values, t_host=t_host,
                      t_rx=t_rx, dropped=dropped, flags=raw.flags, binary=raw.binary,
                      restart=restart, epoch=self.epoch)
