"""Postprocess four-port runs and apply the Cam IO front-end in ngspice."""
import json
from pathlib import Path
import subprocess
import tempfile

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import skrf as rf

from solve import (CASES,FREQ,HERE,LENGTH,exact_neumann_coplanar_pairs_nH,
                   estimate_single_ended_wire_cap_pF)


def circuit(coupling,sign,closed,stress):
    params=dict(
        sign=sign, contact=1 if closed else 1e9, rise=100e-9 if stress else 10e-6,
        kick=6 if stress else .5, pull=25000 if stress else 40000,
        filter=70e-9 if stress else 100e-9,
        ls=coupling['servo_nH']*1e-9, lv=coupling['limit_nH']*1e-9,
        cm=coupling['single_ended_pF']*1e-12,
        kpair=coupling['mutual_nH']/np.sqrt(coupling['servo_nH']*coupling['limit_nH']))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work/'case.inc').write_text(''.join(f'.param {k}={v:.12e}\n' for k,v in params.items()))
        proc=subprocess.run(['ngspice','-b',HERE/'pickup.cir'],cwd=tmp,capture_output=True,text=True)
        if proc.returncode or not (work/'wave.txt').exists():
            raise RuntimeError(proc.stdout+proc.stderr)
        t,pin,ext = np.loadtxt(work/'wave.txt').T
    assert t[-1]>49.99e-6 and np.isfinite(pin).all()
    return dict(direction=sign,closed=closed,stress=stress,baseline_V=pin[0],
                min_V=pin.min(),max_V=pin.max(),deviation_uV=max(abs(pin-pin[0]))*1e6,
                ext_deviation_mV=max(abs(ext-ext[0]))*1e3,
                margin_V=(.99-pin.max() if closed else pin.min()-2.31))


def analyze(case):
    distance,turns,tail=CASES[case]
    net=rf.Network(str(HERE/f'{case}.s4p'))
    S=net.s
    assert np.allclose(net.f,FREQ) and np.allclose(net.z0,50)
    eye=np.eye(4)
    sigma=float(np.linalg.svd(S,compute_uv=False).max())
    reciprocity=float(abs(S-S.transpose(0,2,1)).max())
    # Short the far terminals and open-circuit the receiver at its near end.
    # With far-end voltages zero the near-end admittance block needs no correction.
    Y=(eye-S) @ np.linalg.inv(eye+S) / 50
    Zloop=np.linalg.inv(Y[:,::2,::2])
    L=np.imag(Zloop)/(2*np.pi*FREQ[:,None,None])*1e9
    band=(FREQ>=30e6)&(FREQ<=70e6)
    Lp,Lv=np.median(L[band,0,0]),np.median(L[band,1,1])
    M=np.median(abs(L[band,1,0]))
    Neumann=exact_neumann_coplanar_pairs_nH(LENGTH,distance,2.,2.)
    cm_near,cm_avg=estimate_single_ended_wire_cap_pF(LENGTH,distance,2.,2.)
    c_single=cm_near if turns==0 else cm_avg + tail/LENGTH*(cm_near-cm_avg)
    idx=int(np.argmin(abs(FREQ-1e8)))
    s31=20*np.log10(np.maximum(abs(S[:,2,0]),1e-12))
    result=dict(distance_mm=distance,turns=turns,tail_mm=tail,sigma_max=sigma,
                reciprocity_abs=reciprocity,servo_nH=Lp,limit_nH=Lv,
                mutual_nH=M,mutual_band_nH=[abs(L[band,1,0]).min(),abs(L[band,1,0]).max()],
                neumann_nH=Neumann if not turns else None,
                single_ended_pF=c_single,s31_100MHz_dB=s31[idx])
    print(case,result,flush=True)
    assert Lp>0 and Lv>0 and M<np.sqrt(Lp*Lv)
    assert reciprocity<.02 and sigma<1.02
    if not turns:
        assert abs(M/Neumann-1)<.25
    result['responses']=[circuit(result,sign,closed,stress)
                         for sign in (1,-1) for closed in (True,False)
                         for stress in (False,True)]
    return result,s31


def report(results):
    with (HERE/'results.md').open('w') as stream:
        def row(text=''):
            print(text,file=stream)
        row('# Servo to switch harness coupling')
        row()
        row('Four-port openEMS runs with 160 mm of shared routing. Both pairs have 2 mm conductor pitch. '
            'The field results are for differential wire pairs in air. See [assumptions and reproduction](README.md).')
        row()
        row('![Near-end coupling spectra for each harness](pickup.png)')
        row()
        row('| Harness | M (nH) | Straight reference (nH) | S31 at 100 MHz (dB) | Max σ | Max reciprocity error |')
        row('| --- | ---: | ---: | ---: | ---: | ---: |')
        for case,r in results.items():
            ref='—' if r['turns'] else f'{r["neumann_nH"]:.3f}'
            row(f'| [{case}]({case}.s4p) | {r["mutual_nH"]:.4f} | {ref} | {r["s31_100MHz_dB"]:.2f} | '
                f'{r["sigma_max"]:.5f} | {r["reciprocity_abs"]:.2e} |')
        row()
        row('## Coupled transients at the limit input')
        row()
        row('Worst absolute excursions across both assumed polarities and both switch states in each case. '
            'The minimum margin uses the more restrictive of the high and low logic budgets.')
        row()
        row('| Harness | Edge | External node excursion (mV) | MCU excursion (µV) | Remaining logic margin (V) |')
        row('| --- | --- | ---: | ---: | ---: |')
        for case,r in results.items():
            for stress in (False,True):
                group=[d for d in r['responses'] if stress==d['stress']]
                row(f'| {case} | {"100 ns stress" if stress else "10 µs"} | '
                    f'{max(d["ext_deviation_mV"] for d in group):.3f} | '
                    f'{max(d["deviation_uV"] for d in group):.2f} | '
                    f'{min(d["margin_V"] for d in group):.3f} |')
        row()
        row('The first column of voltages is measured at EXT in the model. The second uses the filtered MCU pin. '
            'These values apply to the stated model and stimuli. Ground bounce, connector resistance, third wires, '
            'ESD discharge and powered module behavior require separate checks.')


def main():
    results={}
    fig,ax=plt.subplots(figsize=(8,4.4),layout='constrained')
    for case in CASES:
        result,s31=analyze(case)
        results[case]=result
        ax.plot(FREQ/1e6,s31,label=case,linewidth=1.65)
    ax.set(title='Servo power pair to limit pair · 160 mm overlap',
           xlim=(5,500),xlabel='Frequency (MHz)',ylabel='Near-end coupling S31 (dB)')
    ax.grid(alpha=.2)
    ax.legend(frameon=False,ncol=2)
    fig.savefig(HERE/'pickup.png',dpi=170)
    (HERE/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    report(results)


if __name__=='__main__':
    main()
