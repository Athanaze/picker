"""One TPS56837H pulse plus freewheel. No proprietary model or servo model."""
import argparse
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import product
from math import cos, exp, pi, sin, sqrt
from pathlib import Path
import re
import subprocess
import tempfile

DOC = Path(__file__).with_suffix('.md')
LIMIT, TAIL = 7.4, .003
RHS, RLS, DCR, ESR = .0204, .0095, .014, .001


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


@dataclass(frozen=True)
class Case:
    # SI units. Target is the time-average rail voltage under the initial load.
    target: float = .609*(1+21300*1.0025/(2000*.9975))
    vin: float = 12.6
    freq: float = 500e3
    inductance: float = 5.64e-6
    cap: float = 42e-6
    load: float = 3.

    def segment(self, state, high, t, initial, final):
        """Exact damped LC evolution for one switch state and linear load ramp."""
        if t == 0:
            return state
        i, v = state
        l, c = self.inductance, self.cap
        r = DCR + (RHS if high else RLS)
        vs = self.vin if high else 0.
        # j = iL - Iload. C v' = j. L j' = Vs - v - (r+ESR)j - r Iload - L Iload'.
        slope = (final-initial)/t
        jp = -c*r*slope
        vp = vs-l*slope-(r+ESR)*jp
        jh, vh = i-initial-jp, v-(vp-r*initial)
        a = (r+ESR)/(2*l)
        w = sqrt(1/(l*c)-a*a)
        ct, st = exp(-a*t)*cos(w*t), exp(-a*t)*sin(w*t)/w
        return (final+jp + (ct-a*st)*jh - st*vh/l,
                vp-r*final + st*jh/c + (ct+a*st)*vh)

    def cycle(self, duty):
        """Solve the two-state affine periodic map, then integrate by volt balance."""
        def step(x, high):
            t = (duty if high else 1-duty)/self.freq
            return self.segment(x, high, t, self.load, self.load)

        def period(x):
            return step(step(x, True), False)

        p, q = period((0., 0.))
        a, c = period((1., 0.))
        b, d = period((0., 1.))
        a, b, c, d = 1-a+p, p-b, q-c, 1-d+q
        det = a*d-b*c
        start = (d*p-b*q)/det, (a*q-c*p)/det
        mid = step(start, True)
        # Integral of I_L during ON equals load charge plus capacitor charge change.
        charge = self.load*duty/self.freq + self.cap*(mid[1]-start[1])
        mean = self.vin*duty - (DCR+RLS)*self.load - (RHS-RLS)*charge*self.freq
        return start, mean

    @lru_cache(None)
    def steady(self):
        lo, hi = 0., 1.
        for _ in range(46):
            duty = (lo+hi)/2
            start, mean = self.cycle(duty)
            if mean < self.target:
                lo = duty
            else:
                hi = duty
        check(abs(mean-self.target) < 1e-8 and start[0]>0, 'Invalid CCM starting point')
        return start, duty/self.freq

    def peak(self, phase, fall):
        """Return first crest of the output rail after the load step."""
        start, ton = self.steady()
        check(0 <= phase <= 1 and fall >= 0, 'Bad timing')
        t0 = ton*phase
        before = self.segment(start, True, t0, self.load, self.load)
        a = min(fall, ton-t0)
        split = self.load+(TAIL-self.load)*a/fall if fall else TAIL
        x = self.segment(before, True, a, self.load, split)
        x = self.segment(x, False, fall-a, split, TAIL)
        x = self.segment(x, True, max(0., ton-t0-fall), TAIL, TAIL)

        def slope(t):
            i, v = self.segment(x, False, t, TAIL, TAIL)
            return (i-TAIL)/self.cap - ESR*(v+(DCR+RLS)*i+ESR*(i-TAIL))/self.inductance

        lo, hi = 0., pi/2*sqrt(self.inductance*self.cap)
        check(slope(lo)>0>slope(hi), 'Outside first-crest model')
        for _ in range(43):
            mid = (lo+hi)/2
            if slope(mid)>0:
                lo = mid
            else:
                hi = mid
        i, v = self.segment(x, False, hi, TAIL, TAIL)
        check(i>0, 'Crest after current reversal')
        return v+ESR*(i-TAIL)


HIGH = Case()
NOM = Case(6.99, 12., 500e3, 4.7e-6, 60e-6)
LOW = replace(HIGH, vin=9.9, freq=400e3)
SLOW = replace(LOW, freq=300e3)
OVERLOAD = replace(LOW, load=4.)
FALLS = (0., .2e-6, 1e-6)
UPPER_CAP = 102e-6


def spice(case, phase, fall):
    """Independent transient integration using the same initial condition and timing."""
    (i, v), ton = case.steady()
    delay = max(1e-12, ton*phase)
    end = delay+max(1e-12, fall)
    deck = f"""Last pulse release
Vg in 0 {case.vin}
Vtim t 0 PWL(0 1 {ton} 1 {ton+1e-12} 0)
Sh in sw t 0 hi
Sl sw 0 0 t lo
.model hi SW(Ron={RHS} Roff=1e10 Vt=0.5)
.model lo SW(Ron={RLS} Roff=1e10 Vt=-0.5)
L1 sw d {case.inductance} IC={i}
Rd d out {DCR}
Re out c {ESR}
Co c 0 {case.cap} IC={v}
Istep out 0 PWL(0 {case.load} {delay} {case.load} {end} {TAIL})
.options reltol=1e-7
.tran 1n 8u uic
.meas tran pk max v(out) from=1p to=8u
.end
"""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'pulse.cir'
        path.write_text(deck)
        proc = subprocess.run(['ngspice','-b',path.name], cwd=tmp, capture_output=True, text=True, check=True)
    pk = re.search(r'^pk\s*=\s*([0-9.eE+-]+)', proc.stdout, re.M)
    check(pk, 'No ngspice peak')
    return float(pk[1])


@lru_cache(None)
def sweep(case):
    """Find the largest peak for each load fall time across the active pulse."""
    peaks = []
    for fall in FALLS:
        values = [case.peak(p/100, fall) for p in range(101)]
        check(max(values) == values[0], 'Re-evaluate peak timing')
        peaks.append(values[0])
    return tuple(peaks)


def verify():
    for case, reference in ((NOM, 7.063), (HIGH, 7.244)):
        check(abs(case.peak(1., 0)-reference)<.002, 'End-of-pulse benchmark')
    # Use the 9.9 V adverse bus from the shared 5 A screen. Vary effective
    # capacitance independently of Vout to exercise the model's sensitivity.
    grid = [replace(HIGH, vin=v, freq=f, inductance=l, cap=c)
            for v, f, l, c in product((9.9, 10.5, 12., 12.6), (400e3, 500e3),
                                      (3.76e-6, 4.7e-6, 5.64e-6),
                                      (HIGH.cap, NOM.cap, UPPER_CAP))]
    worst = max(grid, key=lambda c: max(sweep(c)))
    check(worst == LOW and abs(max(sweep(worst))-7.364907)<.0001,
          'Re-evaluate the highest 3 A peak')
    check(max(sweep(worst)) < LIMIT < min(max(sweep(SLOW)), max(sweep(OVERLOAD))),
          'Re-evaluate the sensitivity cases')
    checks = [(NOM,0.,0.), (NOM,1.,0.), (HIGH,0.,0.), (HIGH,.5,.2e-6), (HIGH,1.,0.),
              (LOW,0.,0.), (LOW,.9,1e-6), (LOW,0.,1e-6), (SLOW,0.,0.), (OVERLOAD,0.,0.),
              (replace(LOW,cap=UPPER_CAP,inductance=3.76e-6),.25,.2e-6)]
    errors = [abs(spice(c,p,t)-c.peak(p,t)) for c,p,t in checks]
    check(max(errors)<.0001, 'ngspice disagreement')
    print(f'{len(grid)*len(FALLS)*101:,} high-static timing cases. '
          f'{len(errors)} checks agree with ngspice within 0.1 mV.')
    return len(grid), len(checks)


def report(grid_count, spice_count):
    cases = [
        ('Nominal', NOM),
        ('High static', HIGH),
        ('High static, 2019 curve', replace(HIGH,cap=61e-6)),
        ('High static, 2016 curve', replace(HIGH,cap=79e-6)),
        ('Longer pulse', replace(LOW,vin=10.5)),
        ('Low bus, 2 A', replace(LOW,load=2.)),
        ('Low bus, 2.5 A', replace(LOW,load=2.5)),
        ('Low bus, 3 A', LOW),
        ('Low bus, upper capacitance', replace(LOW,cap=UPPER_CAP)),
        ('Sensitivity, slower switching', SLOW),
        ('Sensitivity, 4 A', OVERLOAD),
    ]
    rows = []
    for label, c in cases:
        peaks = sweep(c)
        reserve = .5*c.cap*(LIMIT**2-peaks[0]**2)
        cells = ''.join(f' {v:.3f} |' for v in peaks)
        rows.append(f'| {label} | {c.vin:g} | {c.freq/1000:g} | {c.cap*1e6:g} | '
                    f'{1e6*c.steady()[1]:.3f} | {c.peak(1.,0):.3f} |{cells} '
                    f'{1000*(LIMIT-peaks[0]):+.0f} | {reserve*1e6:+.1f} |')
    peak = max(sweep(LOW))
    charge = LOW.cap*(LIMIT-peak)
    energy = .5*LOW.cap*(LIMIT**2-peak**2)
    return f"""# Rev E3 servo voltage after a sudden load release

**Keep loaded motion on hold until the physical board and servos have been tested.** With six output capacitors per axis and a 6.99 V target, the highest simulated 3 A peak in the 400–500 kHz sweep is {peak:.3f} V. This leaves only {energy*1e6:.1f} µJ to the provisional 7.4 V ceiling. Slower switching or a larger load can cross it even before a motor returns energy.

## Last pulse on either axis

A load can disappear just as the high-side switch turns **on**, leaving the whole pulse feeding the bank. At 12.6 V and 500 kHz the high-static case then reaches {max(sweep(HIGH)):.3f} V. A release at [turn-off](filter.md#load-release-at-peak-inductor-current) gives only {HIGH.peak(1.,0):.3f} V.

The [TI TPS56837H data sheet, §§6.3.1, 6.3.7 and 6.3.12](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=12) describes a timed high-side pulse, possible frequency reduction above 62% duty and overvoltage protection near 125% of target. That protection cannot enforce 7.4 V. Assume the active pulse finishes and no subsequent pulse starts. The 500 kHz frequency is typical. The 400 and 300 kHz cases explore longer pulses. Neither is a measured operating point or a guaranteed lower bound.

The total load is 3 A unless specified. It drops to 3 mA. **End** assumes abrupt release at high-side turn-off. Each of the next three columns gives the maximum across 101 release times from turn-on through turn-off, for the indicated linear fall duration. Every sweep peaked at turn-on. The last columns give voltage and stored energy remaining to 7.4 V for the abrupt sweep. Negative values indicate overshoot.

| Case | Local V | kHz | µF | On µs | End V | Abrupt V | 0.2 µs V | 1 µs V | mV left | µJ left |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(rows)}

The full 3 A sweep evaluates {grid_count*101*len(FALLS):,} combinations at {HIGH.target:.5f} V high static. It covers local inputs of 9.9, 10.5, 12 and 12.6 V, switching at 400 and 500 kHz, 3.76, 4.70 and 5.64 µH, and 42, 60 and 102 µF. The low bus comes from the [adverse 5 A input calculation](thermal.md#where-the-adapter-reaches-5-a). The table gives selected cases and extra sensitivities. Nominal uses 6.99 V and 4.7 µH. Other rows use 5.64 µH and the [high feedback estimate](filter.md#setpoint-startup-and-supervision). The [biased bank values](filter.md#capacitance-under-bias) are estimates. The sweep varies them independently to test sensitivity. No minimum capacitance or servo current limit has been established.

## How little braking energy fits

At the 9.9 V, 400 kHz, 3 A crest, the 42 µF bank has about **{charge*1e6:.2f} µC** of charge headroom. Treat the crest as the voltage of a fixed, isolated capacitor. Then ΔQ = C × (7.4 − Vpeak) and ΔE = ½ C × (7.4² − Vpeak²). A net current into the bank of 100 mA would use that headroom in {charge/.1*1e6:.1f} µs. At 500 mA it takes {charge/.5*1e6:.1f} µs. A 100 mA return lasting 20 µs would reach approximately {peak+.1*20e-6/LOW.cap:.3f} V.

These are illustrative post-crest calculations. They do not predict S2000ML braking waveforms or establish a safe energy allowance. Harness inductance, capacitor bias, simultaneous current return during the active pulse and other losses can change the plug voltage. The two rails are independent. There is no dedicated braking sink.

## Model checks and bench decision

[phase.py](phase.py) solves the linear series LC equations within each switch state and load interval. It calculates periodic initial current and voltage, adjusts duty for the target mean voltage, then finds the first output crest during freewheel. The model uses 20.4 and 9.5 mΩ high and low switches, 14 mΩ winding resistance and 1 mΩ bank ESR. It omits the control loop, extra pulses, harness, contact inductance, servo capacitance, regeneration and switching spikes.

Run `python3 sim/phase.py` from Rev E3 with ngspice on PATH. The script checks {spice_count} independent ngspice integrations of the same circuit and timings to 0.1 mV, checks the nominal and high-static turn-off benchmarks to 2 mV and verifies this report. Run `python3 sim/release.py` to compare all five [passive cases](filter.md#load-release-at-peak-inductor-current) against the timing model. Use `python3 sim/phase.py --write` to regenerate this report. Agreement tests the calculations only.

1. Start with electronic loads, lights off and servos disconnected. Measure the actual switch on-time and converter input. Sweep asynchronous releases at several slew rates, starting with low current. Check the bank and distal plug at once at high and low line and on a warm board. Stop on overshoot, dropout, excessive heating or oscillation.
2. Confirm the servo limits and [verify stability](filter.md#before-connecting-the-servos). Only then test unloaded reversals on a restrained fixture. Record synchronized plug voltage and bidirectional current. [capture.py](capture.py) integrates negative power and reports `largest_reverse_event` per port. Review the [event warnings](README.md#recording-real-motion) and check the raw traces for clipping, noise, probe bandwidth, polarity and channel alignment.
3. Compare the plug peaks including measurement uncertainty to the verified servo limits. Do not proceed to loaded use until the voltage, current and thermal limits hold at both axes under representative motion. If braking pushes voltage too high, measure returned pulse energy, size a sink or clamp and repeat the stability, thermal and fault checks.
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true')
    args = parser.parse_args()
    out = report(*verify())
    if args.write:
        DOC.write_text(out,encoding='utf-8')
    else:
        check(DOC.read_text(encoding='utf-8')==out, 'Review and regenerate phase.md')
