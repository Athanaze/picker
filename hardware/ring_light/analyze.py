"""Ring-light operating points, geometric illumination and heat sensitivity. Standard library."""
from argparse import ArgumentParser
from math import cos, isclose, pi, sin, sqrt
from pathlib import Path

OUTPUT = Path(__file__).with_name('performance.md')
LED = 'https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132'
RES = 'https://datasheet.lcsc.com/datasheet/pdf/0a975aaa49b7c97f38a963127be4a823.pdf?productCode=C17887'
# Approximate readings of the manufacturer's typical graphs on p. 5.
# Current in mA, forward voltage in V, relative intensity at 60 mA.
CURVE = ((5, 2.67, .082), (10, 2.73, .177), (12, 2.75, .212),
         (15, 2.78, .268), (20, 2.82, .368), (25, 2.86, .457),
         (30, 2.90, .531), (35, 2.92, .618), (40, 2.95, .699),
         (45, 2.98, .771), (50, 3.00, .851), (55, 3.03, .933), (60, 3.05, 1.0))
BRANCHES, SERIES = 24, 3
N = BRANCHES * SERIES
R, LIMIT = 300., .5
R_LOW = R * (1 - .01 - .0001 * 60)
R_HIGH = R * (1 + .01 + .0001 * 60)
RADIUS, INNER, OUTER = .090, .075, .095
AREA = pi * (OUTER**2 - INNER**2)
ROOM = 30.
PITCH = 2 * RADIUS * sin(pi / N)
# Translate the full curve by the 60 mA part spread, measurement and hot-die scenarios.
LOW = 2.8 - 3.05 - .1 - .002 * 60
HIGH = 3.4 - 3.05 + .1


def solve(supply, resistance, offset, series=SERIES):
    """Piecewise solution of V = IR + series * Vf(I). No extrapolation."""
    for (i, u, f), (j, v, g) in zip(CURVE, CURVE[1:]):
        a = i * .001 * resistance + series * (u + offset)
        b = j * .001 * resistance + series * (v + offset)
        if a <= supply <= b:
            t = (supply - a) / (b - a)
            amps = (i + t * (j - i)) * .001
            vf = u + offset + (v - u) * t
            watts = resistance * amps**2
            assert isclose(amps * supply, watts + series * amps * vf, rel_tol=1e-10)
            return amps, watts, (f + t * (g - f)) * 22
    raise ValueError('LED curve does not cover the requested drive current')


def illuminance(lumens, z, r=0., theta=0.):
    """Lux on a parallel plane at axial separation z, evaluated at polar point r, theta."""
    return sum((z / (z*z + (r-RADIUS)**2 + 2*r*RADIUS*(1-cos(theta - j*2*pi/N))))**2
               for j in range(N)) * lumens / (N * pi)


def intercepted(radius, z):
    """Integrate one off-axis Lambertian point over a coaxial disk."""
    a = radius**2 - z**2 - RADIUS**2
    return .5 * (1 + a / sqrt(a*a + 4*z*z*radius*radius))


def report():
    typical = solve(12, R, 0)
    worst = solve(12.6, R_LOW, LOW)
    amps = BRANCHES * typical[0]
    peak = BRANCHES * worst[0]
    lumens = N * typical[2]
    assert 0.012 < typical[0] < .013 and amps < peak < LIMIT
    rows = [f"""# Light, current and cooling estimates

At 12 V the bare ring draws about **{amps:.2f} A ({12*amps:.1f} W)** in the typical model. Estimated output is **{lumens:.0f} lm** before a diffuser. The highest intact load tested draws **{peak:.3f} A**. Verify the actual current, brightness and temperatures before using the camera board’s 0.5 A output. The robot's shared 5 A supply must also have room for the light.

## Electrical model

The design has {BRANCHES} parallel branches of three [Honglitronic HR6 LEDs](https://jlcpcb.com/partdetail/C516132) and one [300 Ω resistor](https://jlcpcb.com/partdetail/18575-1206W4F3000T5E/C17887) each. The solver interpolates the [typical curves on page 5]({LED}#page=5) and solves `Vring = 3 × Vf(I) + I × R`. Voltages below are measured at the ring. Cable, relay and upstream voltage drops may dim it further.

| Case | V at ring | mA per branch | A total | W total | mW per resistor |
|---|---:|---:|---:|---:|---:|"""]
    for name, supply, resistance, shift in (
            ('Low supply, high Vf', 11.4, R_HIGH, HIGH),
            ('Typical', 11.4, R, 0), ('Typical', 12, R, 0), ('Typical', 12.6, R, 0),
            ('Warm', 12, R_LOW, -.120), ('High supply, low hot Vf', 12.6, R_LOW, LOW)):
        current, loss, _ = solve(supply, resistance, shift)
        rows.append(f'| {name} | {supply:g} | {1000*current:.2f} | {BRANCHES*current:.3f} | '
                    f'{BRANCHES*current*supply:.2f} | {loss*1000:.1f} |')
    bound = (12.6 - LIMIT * R_LOW / BRANCHES) / SERIES
    rows.append(f"""
At 60 mA, Vf is 2.8–3.4 V with ±0.1 V measurement allowance. Shifting the typical curve by −0.35 V or +0.45 V extrapolates this spread to lower currents. The warm stress adds an assumed −2 mV/K over 60 K. The combined low hot shift is {LOW:.2f} V. The [resistor sheet]({RES}) gives 1% tolerance and ±100 ppm/K. The two extremes include 60 K of drift. All branches take the same extreme together.

These are sensitivity cases. Low-current Vf has no specified minimum. At 12.6 V with {R_LOW:.1f} Ω, all branches at {1000*LIMIT/BRANCHES:.2f} mA would reach the output limit if each LED dropped **{bound:.2f} V**. Check actual hot current and reserve margin. There is no reverse-polarity protection.

### Faults on a single branch

The remaining 23 branches use the high-supply, low hot Vf case.

| Fault | A total | mW in affected resistor |
|---|---:|---:|""")
    for name, count in [('One LED open', None), ('One LED shorted', 2),
                        ('Two LEDs shorted', 1), ('Three LEDs shorted', 0)]:
        current, loss = (0., 0.) if count is None else solve(12.6, R_LOW, LOW, count)[:2]
        rows.append(f'| {name} | {(BRANCHES-1)*worst[0]+current:.3f} | {loss*1000:.0f} |')
    rows.append(f"""
The 1206 resistor is rated 250 mW through 70 °C with derating above that. A branch can overheat even when total current stays below 0.5 A. A shorted resistor defeats its branch current limit. Use a protected source, inspect for bridges and test with current limiting before relay operation.

## Bare ring on a flat target

The [LED sheet]({LED}#page=3) gives 120° full width at half intensity, nominal 4000 K (3800–4250 K), minimum Ra 95 and typical 22 lm **at 60 mA**. At {1000*typical[0]:.1f} mA the estimated relative intensity is {typical[2]/22:.2f}. Flux assumes the angular distribution stays the same. Check colour and camera exposure at the actual current. The supplier sheet is marked under development.

Each LED is a forward-facing Lambertian point source on a 90 mm radius, spaced every 5° ({1000*PITCH:.2f} mm chord). For parallel planes each contributes `E = (lumens per LED / π) × z² / d⁴`, where z is the axial gap and d the full source-to-point distance in metres. No reflections, lens shadows or ambient light are included.

| Distance from LEDs | Centre lux | Lux 50 mm off centre |
|---|---:|---:|""")
    for z in (.15, .30, .50):
        centre = illuminance(lumens, z)
        assert isclose(centre, lumens/pi*z*z/(z*z+RADIUS**2)**2)
        rows.append(f'| {z*100:.0f} cm | {centre:.0f} | {illuminance(lumens,z,.05):.0f} |')
    rows.append("""
## Diffuser spacing

Compare illumination on the **inside face** of a flat 150–190 mm annular diffuser. The first percentage compares a point halfway between adjacent LEDs to a point over one LED at the same radius. The second estimates how much light strikes the annulus directly by integrating the same angular model. Uncaptured rays can escape around its edges. Neither column predicts printed plastic transmission.

| Gap from emitting surface | Midpoint / peak | Flux hitting annulus |
|---|---:|---:|""")
    for mm in (4, 6, 8, 10, 12):
        z = mm / 1000
        ratio = illuminance(lumens, z, RADIUS, pi/N) / illuminance(lumens, z, RADIUS)
        fraction = intercepted(OUTER, z) - intercepted(INNER, z)
        assert 0 < ratio <= 1 and 0 < fraction <= 1
        rows.append(f'| {mm} mm | {ratio:.1%} | {fraction:.1%} |')
    rows.append(f"""
Start bare for maximum output. For visible dots or multiple reflections, try a removable opal insert at 8 mm. A wider outer lip or reflective sidewall can recover some spill. Compare a thin white ABS sample and opal plastic at fixed camera exposure and white balance. Check for layer stripes, colour shift and heat build-up.

## Thermal sensitivity at 30 °C

The 1.6 mm FR-4 ring has {AREA*10000:.1f} cm² per face before mounting holes. Treat all electrical power as heat, with no heat sink or cooling through wires. A uniform-temperature sheet gives `T = 30 °C + watts / (exposed faces × area × h)`, where h is an assumed effective surface coefficient including convection and radiation.

| Exposed faces | h in W/(m²·K) | Typical {12*amps:.2f} W | High {12.6*peak:.2f} W |
|---|---:|---:|---:|""")
    for faces, h in ((2, 15), (2, 10), (2, 5), (1, 5)):
        temps = [ROOM + w/(AREA*faces*h) for w in (12*amps, 12.6*peak)]
        rows.append(f'| {faces} | {h} | {temps[0]:.0f} °C | {temps[1]:.0f} °C |')
    rows.append("""
The one-face case illustrates restricted cooling. Treat extreme values as failed scenarios. Uniform heat spreading misses local hot spots and this calculation cannot establish LED junction temperature. The LED sheet lists 85 °C maximum operating ambient and 110 °C maximum junction. Check local air, LED solder points, resistor bodies and the diffuser after thermal soak at the highest intended supply in the final mount. Verify junction headroom separately before continuous use.

Run `python3 analyze.py` in this folder to check the saved figures. Use `python3 analyze.py --write` to refresh this report after reviewing model changes.""")
    return '\n'.join(rows) + '\n'


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    result = report()
    if args.write:
        OUTPUT.write_text(result, encoding='utf-8')
    elif OUTPUT.read_text(encoding='utf-8') != result:
        raise SystemExit('Stale performance report')
    print('Checked electrical, fault, illumination and thermal estimates.')
