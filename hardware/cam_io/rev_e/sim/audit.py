"""Check the Rev E5 mesh inputs, balance, assumptions, convergence and report."""
import argparse
import json
from pathlib import Path
import re

import screen as s

HERE=Path(__file__).resolve().parent


def verify():
    s.check_parts()
    paths=s.sources()
    dc=json.loads((HERE/'copper.json').read_text())
    heat=json.loads((HERE/'thermal.json').read_text())
    paths['rev_e/sim/copper.json']=s.sha(HERE/'copper.json')
    if heat['sha256']!=paths or dc['refill'] or dc['sha256']!=s.sha(s.BOARD):
        raise ValueError("Changed inputs or saved fills. Run screen.py")
    if dc['currents_A']!=s.loading() or dc['stack']['effective_copper_um']!=[30.,15.2,15.2,30.]:
        raise ValueError("Recheck current paths and copper thickness")
    for pitch in s.GRIDS:
        row=dc[str(pitch)]
        if row['summary']!=s.summary(row['nets']) or set(row['nets'])!=set(s.loading()):
            raise ValueError("Incomplete DC results")
        for net,r in row['nets'].items():
            actual_pitch=s.LOCAL_GRIDS[pitch] if net in s.RAILS or net.startswith('SW') else pitch
            if r['pitch_mm']!=actual_pitch:
                raise ValueError(f"Recheck meshing {net}")
            current=dc['currents_A'][net]
            if abs(sum(current.values()))>1e-9 or r['residual_uA']>10 or r['loss_mW']<0:
                raise ValueError(f"Unbalanced DC case {pitch}, {net}")
            if abs(sum(r['mV'][p]*i for p,i in current.items())-r['loss_mW'])>.003:
                raise ValueError(f"DC power error {pitch}, {net}")
        for rail in s.RAILS:
            summary=row['summary'][rail]
            for key,v in summary.items():
                if abs(v-dc['0.075']['summary'][rail][key])>.5:
                    raise ValueError(f"Recheck DC mesh convergence {rail} {key}")
    plated=len(re.findall(r'^\s*\(via\s*$',s.BOARD.read_text(),re.M))
    plated+=len(re.findall(r'\(pad "[^"]*" thru_hole ',s.BOARD.read_text()))
    if plated<1:
        raise ValueError("Recheck plated holes")
    cases=s.test_cases()
    if set(heat['0.125'])!=set(cases) or set(heat['0.1'])!={'2.5A_on_95','3A_off_90','3A_off_95'}:
        raise ValueError("Missing heat cases")
    for pitch in ('0.125','0.1'):
        for name,row in heat[pitch].items():
            scenario,_=s.heat_sources(dc,*cases[name])
            if any(row[k]!=v for k,v in scenario.items()):
                raise ValueError(f"Recheck heat loads {name}")
            if not (row['plated']==plated and row['residual']<1e-6 and row['heat_error']<1e-6):
                raise ValueError(f"Unbalanced thermal case {pitch}, {name}")
            if not all(30<row['max_pad_mean_C'][ref]<=row['front_max_C'] for ref in s.X5R):
                raise ValueError(f"Recheck X5R bank temperatures {name}")
            for ref in ('U3','U4'):
                pins=[ref+'.'+str(n) for n in (6,8,9)]
                loss=row['part_W'][ref]
                for power in ('power_pad_W','isothermal_pad_W'):
                    if abs(sum(row[power][p] for p in pins)-loss)>1e-6:
                        raise ValueError(f"Package power mismatch {name}, {ref}")
                for pin in pins:
                    tj=row['power_pad_C'][pin]+3*s.R_JB*row['power_pad_W'][pin]
                    if abs(tj-row['junction_proxy_C'][ref])>1e-6:
                        raise ValueError(f"Thermal node mismatch {name}, {pin}")
                ideal=row['isothermal_pad_C'][ref]+s.PSI_JB*loss
                fixed=max(row['uncoupled_pad_C'][p] for p in pins)+s.PSI_JB*loss
                if not (abs(ideal-row['isothermal_proxy_C'][ref])<1e-6 and
                        abs(fixed-row['uncoupled_proxy_C'][ref])<1e-6):
                    raise ValueError(f"Recheck package sensitivities {name}, {ref}")
                for field in ('junction_proxy_C','isothermal_proxy_C'):
                    tj=row[field][ref]
                    if not (30<tj and abs(tj-heat['0.125'][name][field][ref])<.03*(tj-30)):
                        raise ValueError(f"Recheck temperature mesh {name}, {ref}, {field}")
    return dc,heat


def report(dc,heat):
    rows=heat['0.125']
    peak=lambda c:max(c['junction_proxy_C'].values())
    def mark(n,d,limit):
        text=f'{n:.{d}f}'
        return f'**{text}**' if n>limit else text
    lines=['<!-- begin figures -->','',
           f'KiCad {dc["kicad"]}, board SHA-256 `{dc["sha256"]}`. '
           f'The saved copper has {next(iter(rows.values()))["plated"]} plated holes including vias.','',
           '### Combined loads at 30 °C','',
           'Each row applies the same DC load to both channels. On adds two 0.5 A lamps and both relay coils. '
           'The first pair of input currents compares 6.99 V nominal and 7.13 V adverse. '
           'The second pair models a sustained 7.40 V stress condition at the provisional servo ceiling. '
           'Tj is the hotter converter estimate at the adverse supply and *h* = 10 W/(m²·K). '
           'Bold flags demand above 5 A or a junction estimate above 150 °C. '
           'Rows beyond a limit extend the model to reveal overload. They are unavailable as operating points.','',
           '| Each servo | Lights | Efficiency | Bench A | Adverse A | Bench Tj °C | 7.40 V A | Adverse A | 7.40 V Tj °C |',
           '|---:|---|---:|---:|---:|---:|---:|---:|---:|']
    for key in s.test_cases():
        c=rows[key]
        if key.startswith(('bench_','compare_')) or c['h_W_m2K']!=10:
            continue
        lines.append(f'| {c["servo_A"]:g} A | {"On" if c["accessories"] else "Off"} | {c["efficiency"]:.0%} | '
                     f'{mark(c["bench"]["input_A"],3,5)} | {mark(c["bench_high"]["input_A"],3,5)} | '
                     f'{mark(peak(rows["bench_"+key]),1,150)} | '
                     f'{mark(c["nominal"]["input_A"],3,5)} | {mark(c["adverse"]["input_A"],3,5)} | '
                     f'{mark(peak(c),1,150)} |')
    lines+=['','### Where the adapter reaches 5 A','',
            'These are calculated DC load boundaries in amperes **per servo**, with total input held at 5 A. '
            'They leave no margin for a motor surge, braking, hot contacts or current-limit tolerances. '
            'Heating can rule out a load before the adapter reaches this point.','',
            '| Rail V | Source V | VIN V | Lights off, 90% | Lights off, 95% | Lights on, 90% | Lights on, 95% |',
            '|---:|---:|---:|---:|---:|---:|---:|']
    for key,(source,cable,out) in s.CORNERS.items():
        bus=source-5*(cable+s.JACK+s.FUSE+s.FET+s.FOIL)
        limits=[]
        for lights in (False,True):
            for e in (.90,.95):
                load=bus*(5-.03-lights*(1+2*bus/360))*e/(2*out)
                if abs(s.electrical(load,lights,e,key)['input_A']-5)>1e-8:
                    raise ValueError('Input current limit mismatch')
                limits.append(f'{load:.2f} A')
        lines.append(f'| {out:.2f} | {source:.1f} | {bus:.1f} | {" | ".join(limits)} |')
    lines+=['','### Would a 6 A supply solve the problem?','',
            'A stronger source can keep delivering current when the 5 A adapter would limit. At a given load the '
            'current still follows the voltage, cable loss and converter efficiency. At the two current limits, '
            'the assumed contact, fuse and transistor resistances give these local losses.','',
            '| Input current | J2 mated | F1 | Q1 | Total of three |',
            '|---:|---:|---:|---:|---:|']
    for amp in (5,6):
        loads=[amp**2*r for r in (s.JACK,s.FUSE,s.FET)]
        lines.append(f'| {amp} A | '+ ' | '.join(f'{w:.2f} W' for w in [*loads,sum(loads)])+' |')
    lines+=['','The following existing load cases come close to 6 A at 11.4 V with 0.20 Ω cable loop resistance, '
            'two 3 A loads and both lights. The model holds the stated input voltage upstream of the cable '
            'even above the adapter limit. These cases illustrate heat at *h* = 10. They do not qualify a 6 A supply, '
            'the mating plug or the protection circuit.','',
            '| Rail V | Efficiency | Demand A | VIN V | Jack pad °C | F1 pad °C | Q1 pad °C |',
            '|---:|---:|---:|---:|---:|---:|---:|']
    for name in ('bench_3A_on_95','3A_on_95','bench_3A_on_90','3A_on_90'):
        c=rows[name]
        x=c[c['heat_input']]
        p=c['max_pad_mean_C']
        lines.append(f'| {x["output_V"]:.2f} | {c["efficiency"]:.0%} | {x["input_A"]:.3f} | '
                     f'{x["protected_V"]:.2f} | {mark(p["J2"],1,85)} | {p["F1"]:.1f} | {p["Q1"]:.1f} |')
    lines+=['','### Bench board at 7.13 V, 11.4 V input and 0.20 Ω lead resistance','',
            'These are simulated temperatures at the pads under the middle cooling assumption. '
            'Bold flags VIN below 10 V where Q1 needs additional characterization, a servo header pad above 80 °C or a jack or [ceramic bank](filter.md#capacitance-under-bias) pad above 85 °C. '
            'Contact interfaces, insulation and the inside of the plug can be hotter than the pads.','',
            '| Each servo | Lights | Efficiency | VIN | Jack W | F1 W | F1 pad °C | Board heat W | J2 pad °C | J5/J6 pad °C | X5R pad °C |',
            '|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for key,c in rows.items():
        if not key.startswith('bench_'):
            continue
        pads=c['max_pad_mean_C']
        v=c['bench_high']['protected_V']
        vin=f'**{v:.2f} V**' if v<10 else f'{v:.2f} V'
        lines.append(f'| {c["servo_A"]:g} A | {"On" if c["accessories"] else "Off"} | {c["efficiency"]:.0%} | '
                     f'{vin} | {c["part_W"]["J2"]:.2f} | {c["part_W"]["F1"]:.2f} | {pads["F1"]:.1f} | '
                     f'{c["heat_W"]:.2f} | {mark(pads["J2"],1,85)} | '
                     f'{mark(max(pads["J5"],pads["J6"]),1,80)} | {mark(max(pads[p] for p in s.X5R),1,85)} |')
    lines+=['','F1 uses 18 mΩ warm in this screen. Measure the [fuse](../entry/README.md#input-fuse) '
            'and the air around it separately. A pad temperature cannot be used as the ambient correction.',
            '','### Cooling sensitivity at 7.40 V with both lights on','',
            'The first three temperature columns are junction estimates. The last two give the hottest mean pad at the jack and either servo header under the middle cooling assumption. '
            'The same temperature flags apply.','',
            '| Each servo | Efficiency | °C at h = 5 | °C at h = 10 | °C at h = 20 | J2 pad °C | J5/J6 pad °C |',
            '|---:|---:|---:|---:|---:|---:|---:|']
    for i in (2,2.5):
        for e in (90,95):
            name=f'{i}A_on_{e}'
            temps=[mark(peak(rows[name+suffix]),1,150) for suffix in ('_h5','','_h20')]
            pads=rows[name]['max_pad_mean_C']
            lines+=[f'| {i} A | {e}% | {" | ".join(temps)} | {mark(pads["J2"],1,85)} | {mark(max(pads["J5"],pads["J6"]),1,80)} |']
    lines+=['','### Both servos at 3 A with the lights off','',
            'All temperatures are in °C. For the same total power, **ideal** ties the three power pads of each IC to a common temperature. '
            '**Finite** gives each pad its own thermal resistance to a common junction. '
            '**Fixed** forces a third of the heat through each pad, including the most isolated one. '
            'The other tables and all pad temperatures use the finite model. '
            'The differences between the estimates show why the actual assembly needs measurements.','',
            '| Rail | Source V | Efficiency | h | Input A | Ideal Tj | Finite Tj | Fixed Tj | Jack | F1 | Header | X5R |',
            '|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    fields=('isothermal_proxy_C','junction_proxy_C','uncoupled_proxy_C')
    for corner,(vin,_,v) in s.CORNERS.items():
        for e in (90,95):
            for h in (10,20):
                name=f'compare_{corner}_3A_off_{e}_h{h}'
                if name not in rows:
                    name=('bench_' if corner=='bench_high' else '')+f'3A_off_{e}'
                c=rows[name]
                if c['heat_input']!=corner or c['h_W_m2K']!=h:
                    raise ValueError(f"Missing comparison {name}")
                t=[mark(max(c[f].values()),1,150) for f in fields]
                pads=c['max_pad_mean_C']
                lines.append(f'| {v:.2f} V | {vin:.1f} | {e}% | {h} | {mark(c[corner]["input_A"],3,5)} | '
                             f'{" | ".join(t)} | {mark(pads["J2"],1,85)} | {pads["F1"]:.1f} | '
                             f'{mark(max(pads["J5"],pads["J6"]),1,80)} | {mark(max(pads[p] for p in s.X5R),1,85)} |')
    shifts=[max(abs(c[f][u]-rows[k][f][u]) for k,c in heat['0.1'].items()
                for u in ('U3','U4')) for f in fields]
    lines+=['','The coefficient *h* is in W/(m²·K). At 7.40 V with the adverse supply, '
            'refining the 0.125 mm grid to 0.100 mm for 2.5 A with lights at 95% and 3 A without lights at both efficiencies '
            f'changed the six junction estimates by at most {shifts[0]:.2f} °C for ideal coupling, '
            f'{shifts[1]:.2f} °C for finite coupling and {shifts[2]:.2f} °C for the fixed heat split. '
            'A fine mesh can still carry large errors from the heat-source and airflow assumptions.',
            '','### DC copper stress','',
            '| Main / local grid in mm | Total copper loss | Channel | Jack to regulator | Feedback to header | Header ground vs MCU | AGND vs PGND |',
            '|---:|---:|---|---:|---:|---:|---:|']
    for pitch in s.GRIDS:
        view=dc[str(pitch)]['summary']
        for rail in s.RAILS:
            r=view[rail]
            lines.append(f'| {pitch:.3f} / {s.LOCAL_GRIDS[pitch]:.3f} | {view["total_mW"]:.1f} mW | {rail} | '
                         f'{r["jack_to_regulator_copper_mV"]:.2f} mV | {r["feedback_to_header_mV"]:.2f} mV | '
                         f'{r["header_vs_mcu_ground_mV"]:.2f} mV | {r["analog_vs_power_ground_mV"]:.3f} mV |')
    return '\n'.join([*lines,'','<!-- end figures -->'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    dc,heat=verify()
    page=HERE/'thermal.md'
    old=page.read_text()
    a,b=old.split('<!-- begin figures -->')
    b=b.split('<!-- end figures -->')[1]
    new=a+report(dc,heat)+b
    if args.write:
        page.write_text(new)
    elif old!=new:
        raise ValueError("Update thermal.md with audit.py --write")
    hot=[k for k,c in heat['0.125'].items() if max(c['junction_proxy_C'].values())>150]
    overloaded=[k for k,c in heat['0.125'].items() if c[c["heat_input"]]["over_5A"]]
    print('Checked Rev E5 copper, heat sources, hashes, convergence and report.')
    print('Above 5 A demand:', ', '.join(overloaded) or 'none')
    print('Above 150 C converter estimate:', ', '.join(hot) or 'none')
    for pins,limit,part in [(('J2',),85,'jack'), (s.X5R,85,'X5R'),(('J5','J6'),80,'servo header')]:
        flags=[k for k,c in heat['0.125'].items() if max(c['max_pad_mean_C'][p] for p in pins)>limit]
        print(f'Above {limit} C at {part} pad:', ', '.join(flags) or 'none')


if __name__=='__main__':
    main()
