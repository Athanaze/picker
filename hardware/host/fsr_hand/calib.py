"""Convert raw readings to FSR resistance, conductance and force.

Circuit per finger:  +3V3 --[FSR]--+--[R_pd]-- GND,  pin = the '+' node.
The ADC reference is the same 3V3, so the reading is ratiometric::

    ratio = value / 65520 = R_pd / (R_pd + R_fsr)
    R_fsr = R_pd * (1 / ratio - 1)
    G_fsr = 1 / R_fsr = ratio / (R_pd * (1 - ratio))

FSR conductance rises roughly proportionally to force over most of the range
(Interlink FSR 400 integration guide), so a per-finger fit of force vs.
conductance is a good calibration model. Everything is relative to the no-load
conductance G0: a fingertip shell usually preloads its FSR, so G0 is often far
from 0. ``fit_channel`` fits a line F = k * (G - G0) or a power law
F = a * (G - G0)^b (better over a wide range), reports 0 N in a small dead band
just above G0, and ``check_fit`` evaluates the fit at its calibration points.

A channel whose G0 is a measured no-load reading has ``zero = "relative"`` and
can be re-zeroed (``Calibration.rezero``). Files made before host 1.1.0 fitted
the power law on G itself, and a fit without a no-load point has no measured
G0: those channels are ``zero = "absolute"``, and ``rezero`` refuses them.
A ``ChannelCal`` made without ``zero`` (by hand, or read from a file without
``"format"``) gets it from its stored points (no points: absolute).
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .protocol import FULL_SCALE, NUM_CH

R_PULLDOWN_DEFAULT = 22_000.0  # ohm, R on the board (0603, swap for another value if needed)
G_STANDARD = 9.80665


def ratio(value: float) -> float:
    return min(max(value / FULL_SCALE, 0.0), 1.0)


def fsr_resistance(value: float, r_pd: float = R_PULLDOWN_DEFAULT) -> float:
    """FSR resistance in ohm (inf when unloaded / value 0)."""
    x = ratio(value)
    if x <= 0.0:
        return math.inf
    if x >= 1.0:
        return 0.0
    return r_pd * (1.0 / x - 1.0)


def fsr_conductance_us(value: float, r_pd: float = R_PULLDOWN_DEFAULT) -> float:
    """FSR conductance in microsiemens (0 when unloaded)."""
    x = ratio(value)
    if x >= 1.0:
        return math.inf
    return 1e6 * x / (r_pd * (1.0 - x))


def value_for_resistance(r_fsr: float, r_pd: float = R_PULLDOWN_DEFAULT) -> float:
    """Expected raw value for a given FSR resistance (inverse of fsr_resistance)."""
    return FULL_SCALE * r_pd / (r_pd + r_fsr)


def best_pulldown(r_fsr_low_force: float, r_fsr_high_force: float) -> float:
    """R_pd that spreads the output best between two FSR resistances.

    The divider's slope d(ratio)/d(ln R_fsr) peaks at R_fsr = R_pd, so the
    geometric mean of the two ends of the range of interest is a good choice.
    """
    return math.sqrt(r_fsr_low_force * r_fsr_high_force)


# Dead band above the no-load conductance G0 (readings in it are reported as 0 N): three standard
# deviations of single no-load readings, but at least DEADBAND_MIN_FRAC and at most DEADBAND_MAX_FRAC
# of the smallest loaded (G - G0), so the lightest calibration weight is never inside it.
DEADBAND_SIGMAS = 3.0
DEADBAND_MIN_FRAC = 0.05
DEADBAND_MAX_FRAC = 0.2
FIT_TOLERANCE = 0.30          # check_fit() warns about calibration points the fit misses by more than this
POWER_B_RANGE = (0.5, 2.0)    # check_fit() warns about a power-law exponent outside this range

# Calibration files carry "format": FILE_FORMAT (since host 1.2.0) and a "zero" per channel. Files without
# "format" were written by host 1.0.0 or 1.1.0; Calibration.load() tells their channels apart (_unmarked_zero()).
FILE_FORMAT = 2
ZERO_RELATIVE = "relative"    # g0_us is the measured no-load reading: the force law is on G - G0, rezero() works
ZERO_ABSOLUTE = "absolute"    # the force law is on G itself (g0_us = 0 or a fitted intercept): no rezero()
ZERO_KINDS = (ZERO_RELATIVE, ZERO_ABSOLUTE)


@dataclass
class ChannelCal:
    model: str = "none"         # "none", "linear" or "power"
    k: float = 0.0              # linear: F = k * (G - g0), N per uS
    g0_us: float = 0.0          # conductance at zero force = the no-load (preload) reading, uS (see zero)
    a: float = 0.0              # power: F = a * (G - g0)^b
    b: float = 1.0
    threshold_us: float = 0.0   # at or below this conductance report 0 N (g0 + a small dead band)
    noise_us: float = 0.0       # standard deviation of single no-load readings, uS (0 = not measured)
    points: List[List[float]] = field(default_factory=list)  # [[G_uS, F_N], ...] used for the fit
    # ZERO_RELATIVE or ZERO_ABSOLUTE: whether g0_us is a measured no-load reading. None (the default, e.g. a law
    # typed in by hand, or a channel of a file without "format") is worked out from the points: relative only
    # if refitting them on G - G0 gives back this law (_unmarked_zero), so rezero() never moves an absolute law.
    zero: Optional[str] = None

    def __post_init__(self) -> None:
        if self.zero is None:
            self.zero = _unmarked_zero(self)
        elif self.zero not in ZERO_KINDS:
            raise ValueError("zero must be one of %s, not %r" % (", ".join(ZERO_KINDS), self.zero))

    def force(self, g_us: float) -> float:
        if not math.isfinite(g_us):
            g_us = 1e9
        if self.model == "none" or g_us <= self.threshold_us:
            return 0.0
        d = g_us - self.g0_us
        if d <= 0.0:
            return 0.0
        if self.model == "linear":
            return max(0.0, self.k * d)
        if self.model == "power":
            return self.a * d ** self.b
        raise ValueError("unknown model %r" % self.model)

    def loaded_points(self) -> List[Tuple[float, float]]:
        return sorted(((g, f) for g, f in self.points if f > 0 and math.isfinite(g)), key=lambda p: p[1])

    def no_load_points(self) -> List[float]:
        """Conductances of the no-load (F = 0) calibration points, uS."""
        return [g for g, f in self.points if f == 0 and math.isfinite(g)]

    def rezero_issue(self) -> str:
        """Why this channel cannot be re-zeroed ("" if it can), as a phrase that follows 'F1 was'."""
        if self.model == "none" or self.zero == ZERO_RELATIVE:
            return ""
        if self.no_load_points():  # absolute although a no-load reading was taken: only host 1.0.0 did that
            return ("made before host 1.1.0, so its force law uses the absolute conductance instead of the rise "
                    "over the no-load reading")
        return "fitted without a no-load (0 N) point, so its force law uses the absolute conductance"

    def describe(self) -> str:
        if self.model == "linear":
            law = "F = %.4g N/uS * (G - %.4g uS)" % (self.k, self.g0_us)
        elif self.model == "power":
            law = "F = %.4g * (G - %.4g uS)^%.3f" % (self.a, self.g0_us, self.b)
        else:
            return "not calibrated"
        return "%s, 0 N up to %.4g uS%s" % (law, self.threshold_us,
                                            "" if self.zero == ZERO_RELATIVE else " (absolute G: no re-zero)")


def deadband_us(min_delta_us: float, noise_us: float = 0.0) -> float:
    """Width of the 0 N band above G0 (see DEADBAND_*)."""
    return min(max(DEADBAND_SIGMAS * noise_us, DEADBAND_MIN_FRAC * min_delta_us),
               DEADBAND_MAX_FRAC * min_delta_us)


def fit_channel(points: Sequence[Sequence[float]], model: str = "auto", noise_us: float = 0.0) -> ChannelCal:
    """Fit force (N) against conductance (uS).

    points: [(G_uS, F_N), ...]. Points with F = 0 are no-load readings, and their mean is G0. A fingertip
    shell often preloads the FSR, so G0 can be far above 0.
    noise_us: standard deviation of single no-load readings. It sets the dead band; 0 means not measured.

    With a no-load point, both models are fitted on G - G0, so F(G0) = 0 whatever the preload:
    linear F = k * (G - G0) (least squares through the no-load point), or power F = a * (G - G0)^b
    (log-log least squares), and the result is zero = "relative" (it can be re-zeroed).
    Without one, the line gets a free offset and the power law uses G itself; there is no measured G0 to
    re-zero against, so the result is zero = "absolute" and Calibration.rezero() refuses it.
    "auto" picks power with 3 or more loaded points, otherwise linear. Check the result with check_fit().
    """
    pts = [(float(g), float(f)) for g, f in points]
    loaded = [(g, f) for g, f in pts if f > 0 and g > 0 and math.isfinite(g)]
    unloaded = [g for g, f in pts if f == 0 and math.isfinite(g)]
    if model == "auto":
        model = "power" if len(loaded) >= 3 else "linear"
    if model not in ("linear", "power"):
        raise ValueError("model must be auto, linear or power")
    if not loaded:
        raise ValueError("need at least one loaded point")
    if model == "power" and len(loaded) < 2:
        raise ValueError("power model needs at least two loaded points")
    keep = [list(p) for p in pts]
    noise = max(0.0, float(noise_us))
    if unloaded:
        g0 = sum(unloaded) / len(unloaded)
        low = [g for g, _ in loaded if g <= g0]
        if low:
            raise ValueError("loaded point(s) at %s uS are not above the no-load reading %.4g uS"
                             % (", ".join("%.4g" % g for g in low), g0))
        ds = [(g - g0, f) for g, f in loaded]
        thr = g0 + deadband_us(min(d for d, _ in ds), noise)
        zero = ZERO_RELATIVE
    else:
        g0, thr, ds = 0.0, 0.0, loaded
        zero = ZERO_ABSOLUTE
    if model == "linear":
        if unloaded or len(ds) == 1:
            k = sum(d * f for d, f in ds) / sum(d * d for d, _ in ds)
            return ChannelCal("linear", k=k, g0_us=g0, threshold_us=thr, noise_us=noise, points=keep, zero=zero)
        n = len(ds)  # no no-load reading: fit the offset as well
        mg = sum(g for g, _ in ds) / n
        mf = sum(f for _, f in ds) / n
        sgg = sum((g - mg) ** 2 for g, _ in ds)
        k = sum((g - mg) * (f - mf) for g, f in ds) / sgg if sgg > 0 else mf / mg
        g0 = mg - mf / k if k else 0.0
        return ChannelCal("linear", k=k, g0_us=g0, threshold_us=thr, noise_us=noise, points=keep, zero=zero)
    xs = [math.log(d) for d, _ in ds]
    ys = [math.log(f) for _, f in ds]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 1.0
    a = math.exp(my - b * mx)
    return ChannelCal("power", a=a, b=b, g0_us=g0, threshold_us=thr, noise_us=noise, points=keep, zero=zero)


@dataclass
class FitCheck:
    rows: List[Tuple[float, float, float]]  # (G_uS, measured F_N, fitted F_N) per loaded calibration point
    errors: List[str]                        # the fit is unusable: do not save it
    warnings: List[str]                      # usable, but some points are off

    @property
    def ok(self) -> bool:
        return not self.errors and not self.warnings


def check_fit(c: ChannelCal, tol: float = FIT_TOLERANCE) -> FitCheck:
    """Evaluate a fit at its own calibration points.

    Errors: a loaded point maps to 0 N, or the force falls as the conductance rises.
    Warnings: a point is off by more than ``tol``, the power-law exponent is outside POWER_B_RANGE, or the
    channel cannot be re-zeroed (zero = "absolute", e.g. a file made before host 1.1.0).
    """
    rows: List[Tuple[float, float, float]] = []
    errors: List[str] = []
    warnings: List[str] = []
    if c.model == "none":
        return FitCheck(rows, errors, warnings)
    issue = c.rezero_issue()
    if issue:
        warnings.append("%s: it cannot be re-zeroed, recalibrate to use re-zero" % issue)
    slope_name, slope = ("k", c.k) if c.model == "linear" else ("b", c.b)
    if not slope > 0:
        errors.append("the fitted force falls as the conductance rises (%s = %.3g): heavier weights read "
                      "lower, so the points are not consistent" % (slope_name, slope))
    elif c.model == "power" and not POWER_B_RANGE[0] <= c.b <= POWER_B_RANGE[1]:
        warnings.append("unusual exponent b = %.3g (an FSR is usually close to 1): check that each weight "
                        "sat centred on the sensor" % c.b)
    for g, f in c.loaded_points():
        fit = c.force(g)
        rows.append((g, f, fit))
        if not fit > 0:
            errors.append("the %.3g N point (%.4g uS) comes out as 0 N (the 0 N band ends at %.4g uS)"
                          % (f, g, c.threshold_us))
        elif abs(fit - f) > tol * f:
            warnings.append("the %.3g N point comes out as %.3g N (%+.0f %%)" % (f, fit, 100.0 * (fit / f - 1.0)))
    return FitCheck(rows, errors, warnings)


def _unmarked_zero(c: ChannelCal) -> str:
    """zero of a channel that does not say (a file without "format", or a ChannelCal made without zero).

    Host 1.1.0 fitted on G - G0 (relative); host 1.0.0 fitted its power law on G itself and its line with a
    free intercept (absolute). Every file keeps the points of each fit, and the fit is deterministic, so the
    channel is relative iff fitting its points on G - G0 the way 1.1.0 (and this version) does gives back its
    stored k, or a and b. That still holds after a 1.1.0 rezero() (which moves only g0_us and threshold_us),
    and it does not rely on fields only 1.1.0 wrote (noise_us), which 1.1.0 also added to the 1.0.0 channels
    of a file it updated. The cases where 1.0.0 gave the same law (one weight with a line, or a no-load
    reading of 0 uS with a power law) come out relative, and re-zeroing them is fine. A law without points
    (typed in by hand) cannot be checked, so it is absolute.
    """
    if c.model == "none":
        return ZERO_RELATIVE
    try:
        ref = fit_channel(c.points, c.model)
        same = ref.zero == ZERO_RELATIVE and (  # ref is absolute if there is no no-load point
            math.isclose(c.k, ref.k, rel_tol=1e-9) if c.model == "linear" else
            math.isclose(c.a, ref.a, rel_tol=1e-9) and math.isclose(c.b, ref.b, rel_tol=1e-9))
    except (ValueError, TypeError, ArithmeticError):  # e.g. a 1.0.0 weight below the no-load reading
        return ZERO_ABSOLUTE
    return ZERO_RELATIVE if same else ZERO_ABSOLUTE


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


_NUMBER_FIELDS = ("k", "g0_us", "a", "b", "threshold_us", "noise_us")


def _channel_issue(cd) -> str:
    """Why a channel entry of a calibration file cannot be used ("" if it can)."""
    if not isinstance(cd, dict):
        return "a channel must be an object, not %s" % json.dumps(cd)[:40]
    if cd.get("model", "none") not in ("none", "linear", "power"):
        return "unknown model %r" % (cd["model"],)
    bad = [k for k in _NUMBER_FIELDS if k in cd and not _is_number(cd[k])]
    if bad:
        return "%s must be a number" % ", ".join(bad)
    pts = cd.get("points", [])
    if not (isinstance(pts, list) and all(isinstance(p, list) and len(p) == 2 and all(map(_is_number, p))
                                          for p in pts)):
        return "points must be a list of [G_uS, F_N] pairs"
    return ""


@dataclass
class Calibration:
    r_pulldown_ohm: List[float] = field(default_factory=lambda: [R_PULLDOWN_DEFAULT] * NUM_CH)
    channels: List[ChannelCal] = field(default_factory=lambda: [ChannelCal() for _ in range(NUM_CH)])
    note: str = ""

    def conductance_us(self, values: Sequence[float]) -> List[float]:
        return [fsr_conductance_us(v, self.r_pulldown_ohm[i]) for i, v in enumerate(values)]

    def resistance_ohm(self, values: Sequence[float]) -> List[float]:
        return [fsr_resistance(v, self.r_pulldown_ohm[i]) for i, v in enumerate(values)]

    def force_n(self, values: Sequence[float]) -> List[float]:
        return [self.channels[i].force(g) for i, g in enumerate(self.conductance_us(values))]

    def check(self) -> Dict[int, FitCheck]:
        """check_fit() of every calibrated channel (index 0..3), e.g. to catch a bad or outdated file."""
        return {i: check_fit(c) for i, c in enumerate(self.channels) if c.model != "none"}

    def rezero(self, values: Sequence[float], channels: Optional[Iterable[int]] = None) -> List[float]:
        """Take the zero again from raw readings made with nothing touching the fingertips.

        The preload drifts (temperature, creep of the fingertip shell). This moves G0 and the 0 N band of
        each calibrated channel to the current reading and keeps the fitted sensitivity. ``values`` are
        mean raw values, e.g. ``mean_values(samples)`` over about 0.2 s. Returns the shift of G0 in uS.

        Raises ValueError, and changes nothing, if one of the channels cannot be re-zeroed (zero = "absolute":
        a file made before host 1.1.0, or a fit without a no-load point). Moving G0 of such a channel would
        change its forces; recalibrate it, or leave it out with ``channels``.
        """
        idx = list(range(NUM_CH) if channels is None else channels)
        bad = {i: self.channels[i].rezero_issue() for i in idx}
        bad = {i: why for i, why in bad.items() if why}
        if bad:
            others = [i for i in idx if i not in bad and self.channels[i].model != "none"]
            raise ValueError(
                "cannot re-zero %s, nothing changed. %s. Recalibrate %s to use re-zero (fsr-hand calibrate "
                "--channel %s --update --out FILE)%s"
                % (", ".join("F%d" % (i + 1) for i in bad),
                   "; ".join("F%d was %s" % (i + 1, why) for i, why in bad.items()),
                   "it" if len(bad) == 1 else "them", next(iter(bad)) + 1 if len(bad) == 1 else "N",
                   ", or re-zero only the other fingers: rezero(values, channels=%s)" % others if others else ""))
        g = self.conductance_us(values)
        shift = [0.0] * NUM_CH
        for i in idx:
            c = self.channels[i]
            if c.model == "none" or not math.isfinite(g[i]):
                continue
            shift[i] = g[i] - c.g0_us
            c.g0_us += shift[i]
            c.threshold_us += shift[i]
        return shift

    def save(self, path: str) -> None:
        d = {"format": FILE_FORMAT}
        d.update(asdict(self))
        with open(path, "w") as f:
            json.dump(d, f, indent=2)

    @classmethod
    def load(cls, path: str) -> "Calibration":
        """Read a file written by save(), including files of host 1.0.0 and 1.1.0 (without "format").

        Raises ValueError, naming the file, if it is not a calibration file (not JSON, wrong structure) or
        has a newer format than this version reads.
        """
        def not_cal(why: str) -> ValueError:
            return ValueError("%s is not a calibration file (%s)" % (path, why))

        with open(path) as f:
            try:
                d = json.load(f)
            except ValueError as e:  # JSONDecodeError, UnicodeDecodeError (a binary file)
                raise not_cal("not JSON: %s" % e) from None
        if not isinstance(d, dict):
            raise not_cal("not a JSON object")
        fmt = d.get("format", 1)  # 1 = no marker: host 1.0.0 or 1.1.0
        if not isinstance(fmt, int) or isinstance(fmt, bool) or fmt < 1:
            raise ValueError("%s: bad calibration file format %r" % (path, fmt))
        if fmt > FILE_FORMAT:
            raise ValueError("%s has calibration file format %d, newer than this fsr_hand reads (%d): update fsr_hand"
                             % (path, fmt, FILE_FORMAT))
        raw_chans = d.get("channels")  # every version wrote all NUM_CH channels
        if not isinstance(raw_chans, list) or len(raw_chans) > NUM_CH:
            raise not_cal('it needs "channels": a list of up to %d objects' % NUM_CH)
        r_pd = d.get("r_pulldown_ohm", [R_PULLDOWN_DEFAULT] * NUM_CH)
        if not (isinstance(r_pd, list) and len(r_pd) == NUM_CH and all(_is_number(r) and r > 0 for r in r_pd)):
            raise not_cal('"r_pulldown_ohm" must be a list of %d resistances > 0' % NUM_CH)
        note = d.get("note", "")
        names = {f.name for f in fields(ChannelCal)}
        chans = []
        for i, cd in enumerate(raw_chans):
            why = _channel_issue(cd)
            if why:
                raise not_cal("F%d: %s" % (i + 1, why))
            if cd.get("zero") is not None and cd["zero"] not in ZERO_KINDS:
                raise ValueError("%s, F%d: zero must be one of %s, not %r"
                                 % (path, i + 1, ", ".join(ZERO_KINDS), cd["zero"]))
            # without "zero" (host 1.0.0 and 1.1.0 never wrote it) ChannelCal works it out from the points
            chans.append(ChannelCal(**{k: v for k, v in cd.items() if k in names}))
        while len(chans) < NUM_CH:
            chans.append(ChannelCal())
        return cls(r_pulldown_ohm=[float(r) for r in r_pd], channels=chans,
                   note=note if isinstance(note, str) else str(note))

    @classmethod
    def with_pulldown(cls, r_pd: float) -> "Calibration":
        return cls(r_pulldown_ohm=[float(r_pd)] * NUM_CH)


def mean_values(samples) -> List[float]:
    """Average raw values of a list of Samples."""
    if not samples:
        raise ValueError("no samples")
    n = len(samples)
    return [sum(s.values[i] for s in samples) / n for i in range(NUM_CH)]
