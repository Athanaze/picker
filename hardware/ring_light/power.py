"""Run ngspice DC simulations including the shared Rev E2 power path."""
import argparse
from pathlib import Path
import tempfile
import subprocess
import re
import analyze as model


def simulate(voltage, line, rail, load, eff, offset, resistor, standalone=False):
    # Ramp from zero current at zero volts for convergence. Flag extrapolation.
    curve = '0,0,' + ','.join(f'{v+offset:.6f},{mA/1000}' for mA,v,_ in model.CURVE)
    deck=['Camera ring operating point',f'Vsrc source 0 {voltage}', '.options reltol=1e-7']
    if standalone:
        deck += ['Vsense source light 0']
    else:
        deck += [f'Rfeed source bus {line}', 'Rcoil bus 0 360', 'Ireserve bus 0 0.03',
                 f'Bpan bus 0 I={rail*load/eff}/max(8,v(bus))',
                 f'Btilt bus 0 I={rail*load/eff}/max(8,v(bus))',
                 'Rswitched bus out 0.50', 'Vsense out light 0']
    for j in range(24):
        start='light'
        for i in range(3):
            end=f'n{j}_{i}'
            deck.append(f'B{j}_{i} {start} {end} I=pwl(v({start},{end}),{curve})')
            start=end
        deck.append(f'R{j} {start} 0 {resistor}')
    deck+=['.control','set numdgt=11','op','print v(light) i(vsense) i(vsrc)','quit','.endc','.end']
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'dc.cir'
        path.write_text('\n'.join(deck)+'\n')
        s=subprocess.run(['ngspice','-b',str(path)],capture_output=True,text=True,check=True)
    def result(key):
        return float(re.search('^'+re.escape(key)+r'\s*=\s*([-+.e0-9]+)',s.stdout,re.M)[1])
    v,amps,total=result('v(light)'),result('i(vsense)'),-result('i(vsrc)')
    theory=model.solve(v,resistor,offset)[0]*24
    error=total-amps
    if not standalone:
        bus=voltage-total*line
        error-=bus/360+.03+2*rail*load/eff/bus
        if abs(v+amps*.5-bus)>1e-5 or bus<=8:raise ValueError('Wiring or collapse')
    if abs(amps-theory)>1e-5 or abs(error)>1e-5 or not (0<amps<.5):
        raise ValueError('Current budget, diode curve or KCL')
    return v,amps,total


def report():
    out=['# One camera output and both servos','',
         'The same 12 V adapter supplies both converters and one illuminated ring through one relay. '
         'Both servo currents are continuous assumptions. Actual peak current, braking, temperature and duty cycle need measurement. '
         'A result above 5 A means unavailable load. A lower result still requires the [thermal](../cam_io/rev_e/sim/thermal.md) '
         'and [hot relay pickup](../cam_io/rev_e/sim/relay.md) checks.','',
         '## Ring alone','',
         '| Corner | Light V | Light A |','|---|---:|---:|']
    for name,v,d,r in [('Nominal',12,0,300),('High draw',12.6,model.LOW,model.R_LOW),('Low draw',11.4,model.HIGH,model.R_HIGH)]:
        x,a,t=simulate(v,0,0,0,1,d,r,True)
        out.append(f'| {name} | {x:.2f} | {a:.3f} |')
    out+=['','## Combined demand','',
          '| Supply and LED corner | A per servo | Efficiency | V at ring | Ring A | Adapter A |',
          '|---|---:|---:|---:|---:|---:|']
    for label,v,line,rail,d,r in [('12 V typical',12,.208,6.99,0,300),
                                  ('11.4 V low line, low hot Vf',11.4,.308,7.13,model.LOW,model.R_LOW)]:
        for load in (0,1,2,2.5,3):
            for eff in ((.95,.90) if load else (.95,)):
                x,a,t=simulate(v,line,rail,load,eff,d,r)
                ratio=f'{eff:.0%}' if load else '—'
                demand=f'**{t:.3f} over**' if t>5 else f'{t:.3f}'
                out.append(f'| {label} | {load:g} | {ratio} | {x:.2f} | {a:.3f} | {demand} |')
    out+=['','## Model and limits','',
          'The [ngspice model](power.py) uses 72 individual piecewise-linear LED characteristics from the '
          '[optical and current study](performance.md) and 24 ballast resistors. Every case checks the analytical solution and current balance. '
          'This is an independent circuit solution using the same part data. The light is not current regulated. Its brightness changes with bus voltage.',
          '',
          'Nominal uses 6.99 V servo rails and a 100 mΩ cable loop. Low line uses 7.13 V and 200 mΩ. '
          'Both include [108 mΩ of input path](../cam_io/rev_e/sim/README.md), a 30 mA reserve, one 360 Ω coil and '
          '500 mΩ from the protected bus to the ring, including 260 mΩ for the accessory fuse, 100 mΩ for the contact and '
          '140 mΩ assumed for terminals and wiring. The second output is disconnected. Converter loads draw constant input power. '
          'This DC calculation assumes a stiff source, closed contacts and intact LEDs. It excludes startup, current limiting, motion transients and adapter collapse. '
          'Check for brightness changes during movement with the real camera and supply.','']
    return '\n'.join(out)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--write',action='store_true')
    dest=Path(__file__).with_suffix('.md')
    data=report()
    if p.parse_args().write: dest.write_text(data)
    if dest.read_text()!=data: raise SystemExit('Recheck power report')
    print('Checked 21 ngspice DC cases including both servo rails and single-output accessory load.')
