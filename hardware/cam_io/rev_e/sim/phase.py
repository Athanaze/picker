"""One TPS56837H pulse plus freewheel. No proprietary model or servo model."""
import argparse
from dataclasses import dataclass, replace
from functools import lru_cache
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
    cap: float = 28e-6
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
NOM = Case(6.99, 12., 500e3, 4.7e-6, 40e-6)
LOW = replace(HIGH, vin=10.5, freq=400e3)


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


def verify():
    for case, reference in ((NOM,7.098), (HIGH,7.302)):
        check(abs(case.peak(1.,0)-reference)<.002, 'End-of-pulse benchmark')
    check(HIGH.peak(0.,0)>LIMIT>HIGH.peak(1.,0), 'Timing-dependent limit crossing')
    checks = [(NOM,0.,0.),(HIGH,0.,0.),(HIGH,.5,.2e-6),(HIGH,1.,0.),
              (LOW,.9,1e-6),(LOW,0.,1e-6),(replace(LOW,cap=42e-6),0.,0.)]
    errors = [abs(spice(c,p,t)-c.peak(p,t)) for c,p,t in checks]
    check(max(errors)<.0001, 'ngspice disagreement')
    print(f'{len(errors)} last-pulse checks agree with ngspice within 0.1 mV.')


def report():
    cases = [
        ('Nominal', NOM),
        ('High static', HIGH),
        ('High static, 2019 curve', replace(HIGH,cap=41e-6)),
        ('High static, 2016 curve', replace(HIGH,cap=52e-6)),
        ('High static, low bus', replace(LOW,freq=500e3)),
        ('High static, longer pulse', LOW),
        ('Longer pulse, 2.5 A', replace(LOW,load=2.5)),
        ('Longer pulse, 35 µF', replace(LOW,cap=35e-6)),
        ('Longer pulse, 42 µF', replace(LOW,cap=42e-6)),
        ('Longer pulse, lower divider', replace(LOW,target=.609*(1+20500*1.0025/(2000*.9975)))),
    ]
    rows = []
    for label, c in cases:
        peaks = []
        for fall in (0.,.2e-6,1e-6):
            values = [c.peak(p/100,fall) for p in range(101)]
            check(max(values)==values[0], 'Re-evaluate peak timing')
            peaks.append(values[0])
        reserve = .5*c.cap*(LIMIT**2-peaks[0]**2)
        cells = ''.join(f' {v:.3f} |' for v in peaks)
        rows.append(f'| {label} | {c.vin:g} | {c.freq/1000:g} | {c.cap*1e6:g} | '
                    f'{1e6*c.steady()[1]:.3f} | {c.peak(1.,0):.3f} |{cells} '
                    f'{1000*(LIMIT-peaks[0]):+.0f} | {reserve*1e6:+.0f} |')
    return f"""# Servo voltage after a sudden load release

**The present circuit can cross the provisional 7.4 V test ceiling in the model even without motor regeneration.** The [earlier 7.302 V result](filter.md#load-release-at-peak-inductor-current) starts at high-side turn-off. A load that disappears just after turn-on leaves the rest of that pulse feeding the output. At the same high-static corner the calculated peak reaches {HIGH.peak(0,0):.3f} V. These are stress cases. The actual servo waveform and acceptable short-pulse voltage are unknown.

## Last pulse on either axis

The [TI TPS56837H data sheet, §§6.3.1, 6.3.7 and 6.3.12](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=12) describes a timed high-side pulse, a possible frequency reduction above 62% duty, and overvoltage protection near 125% of target. That protection is too high to enforce 7.4 V. Assume the active pulse completes and no subsequent pulse starts. Use 500 kHz nominal. The 400 kHz case explores a longer pulse at 10.5 V local input. Neither timing is a guaranteed limit.

A 3 A total load, except where noted, falls linearly to 3 mA. **End** reproduces an abrupt release when the high side turns off. The next three columns give the highest rail voltage in a sweep of 101 release times across the on-time for each fall duration. The largest peak in each sweep occurred at turn-on. The last two columns are signed voltage and capacitor energy remaining to 7.4 V for the abrupt sweep. Negative values indicate overshoot.

| Case | Local V | kHz | µF | On µs | End V | Abrupt V | 0.2 µs V | 1 µs V | mV left | µJ left |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(rows)}

## What the component values mean

* Nominal uses 6.99 V and 4.7 µH. Other cases use 5.64 µH and a {HIGH.target:.5f} V high static target unless the divider changes. This combines the [feedback and temperature assumptions](filter.md#setpoint-startup-and-supervision) with the high inductance tolerance. The 0.609 V feedback limit comes from TI's 5 V continuous-conduction test. Its use here is an extrapolation.
* C25–C27 and C39 on pan, C33–C35 and C43 on tilt are four 22 µF Samsung CL31A226KAHNNNE per rail. Graph 3 of the [2016 sheet](https://www.components-store.kr/datasheets/54/CL31A226KAHNNNE.pdf) and [2019 sheet](https://datasheet.octopart.com/CL31A226KAHNNNE-Samsung-Electro-Mechanics-datasheet-182024232.pdf) suggests about 52 and 41 µF respectively at 7 V. The later graph suggests about 38 µF at 7.4 V. Applying 0.90 × 0.85 and rounding down gives the 28 µF stress point. The graphs use 120 Hz and 0.5 V RMS. Bias, temperature, ageing, frequency and lot variation need measurement. No minimum effective capacitance is established.
* **Options for review.** Five or six equivalent ceramics scale that assumed low point to 35 or 42 µF. A hypothetical 20.5 kΩ / 2 kΩ divider gives 6.75 V nominal and {cases[-1][1].target:.3f} V high static. Neither change is assumed fitted. Check real effective capacitance, the upper limit in TI Table 7-2, layout, startup and loop response before changing the bank. Lower voltage also reduces available torque. Neither change provides a sustained braking sink.

## Model checks and bench decision

[phase.py](phase.py) solves the linear series LC equations exactly within each switch state and linear load interval. It finds the continuous periodic starting current and capacitor voltage, adjusts duty for the target mean voltage, then locates the first output crest during freewheel. It assumes 20.4 and 9.5 mΩ high and low switches, 14 mΩ winding resistance and 1 mΩ bank ESR. There is no controller model, extra pulse, harness, contact inductance, servo capacitance, regeneration or switching spike. Signed energy is ½ C (7.4² − Vpeak²). The result is local to one converter.

Run `python3 sim/phase.py` from Rev E2 with ngspice on PATH. Seven independent ngspice integrations of the same circuit and timings must agree within 0.1 mV. The two end-of-pulse checks must match [the passive calculation](filter.md#load-release-at-peak-inductor-current) within 2 mV. Use `--write` to regenerate this file. Agreement checks arithmetic only.

Before connecting either servo, test asynchronously timed electronic-load releases at increasing current and several slew rates. Scope SW and the voltage across the output bank and at the actual plug. Check low and high bus voltage and hot operation. Separately characterize returned charge and energy during braking on an instrumented fixture. Keep full-load use blocked until the voltage envelope is verified. If necessary, size a clamp or braking sink from the measured data and repeat stability, thermal and fault tests.
"""



if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true')
    args = parser.parse_args()
    verify()
    out = report()
    if args.write:
        DOC.write_text(out,encoding='utf-8')
    else:
        check(DOC.read_text(encoding='utf-8')==out, 'Review and regenerate phase.md')
