#!/usr/bin/env python3
"""openEMS four-port harness simulation, adapted from the Picker hand sensor model.

See ../../../fsr_usb_stm32g431/sim/openems/sim_harness_openems.py.
All runs here use new geometry/lengths, independent excitation files and new loads.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import math
import os
from pathlib import Path
import tempfile

import numpy as np
import skrf as rf
from CSXCAD import ContinuousStructure
from CSXCAD.SmoothMeshLines import SmoothMeshLines
from openEMS import openEMS
from openEMS.physical_constants import EPS0, MUE0

HERE = Path(__file__).resolve().parent
FREQ = np.arange(5e6,501e6,2.5e6)
LENGTH = 160.
CASES = {
    'close': (5.,0,0.),
    'spaced': (10.,0,0.),
    'twisted': (5.,4,0.),
    'tail': (5.,4,16.),
}

def neumann_parallel_filament_nH(L_mm: float, r_mm: float) -> float:
    """Exact closed-form 3D Neumann mutual inductance (nH) between two parallel straight filaments."""
    L = L_mm * 1e-3
    r = r_mm * 1e-3
    hyp = math.hypot(L, r)
    M_H = (MUE0 / (2.0 * math.pi)) * (L * math.log((L + hyp) / r) - hyp + r)
    return M_H * 1e9


def exact_neumann_coplanar_pairs_nH(L_mm: float, D_mm: float, d_srv_mm: float, d_limit_mm: float) -> float:
    """Exact 3D Neumann mutual inductance (nH) between two coplanar untwisted wire pairs."""
    # Servo wires at y_s1 = -D - d_srv/2, y_s2 = -D + d_srv/2
    # Limit   wires at y_f1 = -d_limit/2,     y_f2 = +d_limit/2
    ys1, ys2 = -D_mm - 0.5 * d_srv_mm, -D_mm + 0.5 * d_srv_mm
    yf1, yf2 = -0.5 * d_limit_mm, +0.5 * d_limit_mm
    r11 = abs(yf1 - ys1)
    r22 = abs(yf2 - ys2)
    r12 = abs(yf1 - ys2)
    r21 = abs(yf2 - ys1)
    # Loop mutual inductance: +M(s1,f1) + M(s2,f2) - M(s1,f2) - M(s2,f1) (sign depends on polarity -> abs)
    M = (
        neumann_parallel_filament_nH(L_mm, r11)
        + neumann_parallel_filament_nH(L_mm, r22)
        - neumann_parallel_filament_nH(L_mm, r12)
        - neumann_parallel_filament_nH(L_mm, r21)
    )
    return abs(M)


def estimate_single_ended_wire_cap_pF(L_mm: float, D_mm: float, d_srv_mm: float, d_limit_mm: float,
                                   wire_radius_mm: float = 0.16, h_gnd_mm: float = 15.0, er_ins: float = 2.2) -> float:
    """Approximate 4-conductor 2D Maxwell mutual capacitance matrix over a nearby reference ground/body
    (h_gnd = 15 mm representing arm/frame return) for 28 AWG (r = 0.16 mm) PVC-insulated pairs (er_eff = 2.2).
    Returns (Cm_se_near_pF, Cm_se_avg_pF) from the driven servo supply wire to the asymmetric Limit signal wire `EXT`.
    """
    ys1, ys2 = -D_mm - 0.5 * d_srv_mm, -D_mm + 0.5 * d_srv_mm
    yf1, yf2 = -0.5 * d_limit_mm, +0.5 * d_limit_mm
    coords = [(ys1, h_gnd_mm), (ys2, h_gnd_mm), (yf1, h_gnd_mm), (yf2, h_gnd_mm)]
    P = np.zeros((4, 4), dtype=np.float64)
    fac = 1.0 / (2.0 * math.pi * EPS0 * er_ins)
    for i in range(4):
        yi, zi = coords[i]
        P[i, i] = fac * math.log(2.0 * zi / wire_radius_mm)
        for j in range(4):
            if i == j:
                continue
            yj, zj = coords[j]
            d_ij = math.hypot(yi - yj, zi - zj)
            d_img = math.hypot(yi - yj, zi + zj)
            P[i, j] = fac * math.log(d_img / d_ij)
    C_per_m = np.linalg.inv(P)  # F/m; off-diagonal entries are negative (-C_ij)
    # Closest servo signal wire (idx 1, at -D + d_srv/2) to Limit signal wire (idx 2, at -d_limit/2)
    c_near_pF = abs(C_per_m[1, 2]) * (L_mm * 1e-3) * 1e12
    c_far_pF = abs(C_per_m[1, 3]) * (L_mm * 1e-3) * 1e12
    # Return worst-case single-ended mutual capacitance (untwisted near wire, ~1.0-1.5 pF)
    return float(c_near_pF), float(0.5 * (c_near_pF + c_far_pF))


def add_helical_pair(metal_prop, x0: float, x1: float, y_c: float, z_c: float,
                     R: float, n_twists: int, pigtail_mm: float = 0.0, priority: int = 10):
    """Add exact grid-aligned 3D helical twisted pair (Wire 1 & Wire 2) along x in [x0, x1]."""
    def seg(p0, p1):
        lo = [min(p0[i], p1[i]) for i in range(3)]
        hi = [max(p0[i], p1[i]) for i in range(3)]
        metal_prop.AddBox(lo, hi, priority=priority)

    if n_twists <= 0:
        seg([x0, y_c + R, z_c], [x1, y_c + R, z_c])
        seg([x0, y_c - R, z_c], [x1, y_c - R, z_c])
        return

    xa = x0 + pigtail_mm
    xb = x1
    if pigtail_mm > 0.0:
        seg([x0, y_c + R, z_c], [xa, y_c + R, z_c])
        seg([x0, y_c - R, z_c], [xa, y_c - R, z_c])

    L_tw = xb - xa
    states = [(+R, 0.0), (0.0, +R), (-R, 0.0), (0.0, -R)]
    corners = [(+R, +R), (-R, +R), (-R, -R), (+R, -R)]

    q = L_tw / (4.0 * n_twists)
    n_steps = 4 * n_twists

    spans = [(xa, xa + 0.5 * q, 0)]
    x_cur = xa + 0.5 * q
    for k in range(1, n_steps):
        spans.append((x_cur, x_cur + q, k % 4))
        x_cur += q
    spans.append((x_cur, xb, 0))

    for idx, (xs, xe, st) in enumerate(spans):
        dy1, dz1 = states[st]
        seg([xs, y_c + dy1, z_c + dz1], [xe, y_c + dy1, z_c + dz1])
        seg([xs, y_c - dy1, z_c - dz1], [xe, y_c - dy1, z_c - dz1])

        if idx < len(spans) - 1:
            nxt = spans[idx + 1][2]
            dy2, dz2 = states[nxt]
            cy, cz = corners[st]
            seg([xe, y_c + dy1, z_c + dz1], [xe, y_c + cy, z_c + cz])
            seg([xe, y_c + cy, z_c + cz],   [xe, y_c + dy2, z_c + dz2])
            seg([xe, y_c - dy1, z_c - dz1], [xe, y_c - cy, z_c - cz])
            seg([xe, y_c - cy, z_c - cz],   [xe, y_c - dy2, z_c - dz2])


def _run_harness_excitation(name: str, excite_port: int, n_twists: int, pigtail_mm: float,
                            L_mm: float, D_mm: float, d_srv_mm: float, d_limit_mm: float,
                            freqs: np.ndarray, Zref: float = 50.0):
    """Run one 3D openEMS excitation of port `excite_port` in {1, 2, 3, 4}."""
    unit = 1e-3
    f_max = 3.0e9
    R_limit = d_limit_mm / 2.0
    y_srv_c = -D_mm
    y_limit_c = 0.0

    FDTD = openEMS(NrTS=14800, EndCriteria=1e-9)
    FDTD.SetGaussExcite(f_max / 2.0, f_max / 2.0)
    FDTD.SetBoundaryCond(["PML_6"] * 6)

    CSX = ContinuousStructure()
    FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid()
    mesh.SetDeltaUnit(unit)

    x_pts = [0.0, L_mm]
    if n_twists > 0:
        xa = pigtail_mm
        L_tw = L_mm - xa
        q = L_tw / (4.0 * n_twists)
        if pigtail_mm > 0.0:
            x_pts.append(xa)
        x_pts.append(xa + 0.5 * q)
        for k in range(1, 4 * n_twists):
            x_pts.append(xa + (k + 0.5) * q)
    x_core = SmoothMeshLines(sorted(set(round(v,5) for v in x_pts)),2.5,1.25)

    def extend(core,step):
        margin = np.cumsum(step * 1.22**np.arange(11))
        return np.r_[core[0]-margin[::-1],core,core[-1]+margin]

    x_lines = extend(x_core,2.5)
    y_lines = extend(np.arange(-D_mm-1.,1.1,.5),.5)
    z_lines = extend(np.arange(-1.,1.1,.5),.5)
    mesh.AddLine("x", x_lines)
    mesh.AddLine("y", y_lines)
    mesh.AddLine("z", z_lines)

    srv_cu = CSX.AddMetal("Servo_Pair")
    srv_cu.AddBox([0.0, y_srv_c - d_srv_mm / 2.0, 0.0], [L_mm, y_srv_c - d_srv_mm / 2.0, 0.0], priority=10)
    srv_cu.AddBox([0.0, y_srv_c + d_srv_mm / 2.0, 0.0], [L_mm, y_srv_c + d_srv_mm / 2.0, 0.0], priority=10)

    limit_cu = CSX.AddMetal("Limit_Pair")
    add_helical_pair(limit_cu, 0.0, L_mm, y_limit_c, 0.0, R_limit, n_twists=n_twists, pigtail_mm=pigtail_mm, priority=10)

    ports = [
        FDTD.AddLumpedPort(1, Zref, [0.0, y_srv_c - d_srv_mm / 2.0, 0.0], [0.0, y_srv_c + d_srv_mm / 2.0, 0.0], "y", excite=(1.0 if excite_port == 1 else 0.0), priority=15),
        FDTD.AddLumpedPort(2, Zref, [L_mm, y_srv_c - d_srv_mm / 2.0, 0.0], [L_mm, y_srv_c + d_srv_mm / 2.0, 0.0], "y", excite=(1.0 if excite_port == 2 else 0.0), priority=15),
        FDTD.AddLumpedPort(3, Zref, [0.0, y_limit_c - R_limit, 0.0], [0.0, y_limit_c + R_limit, 0.0], "y", excite=(1.0 if excite_port == 3 else 0.0), priority=15),
        FDTD.AddLumpedPort(4, Zref, [L_mm, y_limit_c - R_limit, 0.0], [L_mm, y_limit_c + R_limit, 0.0], "y", excite=(1.0 if excite_port == 4 else 0.0), priority=15),
    ]

    with tempfile.TemporaryDirectory(prefix=f"openems_cab_{name}_p{excite_port}_") as sim_dir:
        here = Path.cwd()
        try:
            FDTD.Run(sim_dir, verbose=0, engine="multithreaded", numThreads=int(os.getenv("EM_THREADS","2")))
        finally:
            os.chdir(here)  # some openEMS builds leave the process in the run directory
        return waves(Path(sim_dir),excite_port)


def waves(folder,port):
    """Fixed 400-sample record including half-time current offset."""
    def spectrum(name):
        data=np.loadtxt(folder/name,comments='%')
        assert len(data)>=400
        t,y=data[:400].T
        return np.exp(-2j*np.pi*np.outer(FREQ,t))@y
    U=np.stack([spectrum(f'port_ut_{p}') for p in range(1,5)],axis=1)
    I=np.stack([spectrum(f'port_it_{p}') for p in range(1,5)],axis=1)
    return (U-50*I)/(U+50*I)[:,port-1,None]


def excite(task):
    case,port = task
    distance,turns,tail = CASES[case]
    cache = HERE/'cache'
    cache.mkdir(exist_ok=True)
    target = cache/f'{case}-{port}.npy'
    print(f'Starting {case} port {port}',flush=True)
    col = _run_harness_excitation(case,port,turns,tail,LENGTH,distance,2.,2.,FREQ)
    np.save(target,col)
    print(f'Completed {case} port {port}',flush=True)


def assemble(case):
    distance,turns,tail = CASES[case]
    S = np.empty((len(FREQ),4,4),complex)
    for p in (1,3,2,4):
        if not tail and p in (2,4):
            # Reversing x and z exchanges the ports for integer whole turns.
            S[:,:,p-1] = S[:,[1,0,3,2],p-2]
        else:
            S[:,:,p-1] = np.load(HERE/'cache'/f'{case}-{p}.npy')
    assert np.isfinite(S).all()
    net = rf.Network(f=FREQ,s=S,z0=50,f_unit='Hz')
    net.write_touchstone(filename=str(HERE/case),form='ri',write_z0=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cases',nargs='*',default=list(CASES))
    parser.add_argument('--jobs',type=int,default=4)
    a=parser.parse_args()
    todo = [(case,p) for case in a.cases for p in ((1,3,2,4) if CASES[case][2] else (1,3))]
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        for _ in pool.map(excite,todo):
            pass
    for case in a.cases:
        assemble(case)
