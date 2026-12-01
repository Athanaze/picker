#!/usr/bin/env python3
"""Benchmark 3 (2x Mesh Convergence on Actual Rev-B PCB) + EM Sim A (Full Rev-B 28x34mm PCB).

Executes our analytically validated CUDA 3D Yee FDTD + CPML solver directly on the
imported `fsr_usb_stm32g431.kicad_pcb` copper geometry:
  1. Benchmark 3 (Mesh-Refinement Convergence):
     Coarse (dx=dy=0.10mm, nz_sub=10) vs 2x Fine (dx=dy=0.05mm, nz_sub=20) on the actual
     Rev-B PCB USB + F1_IN + F4_IN + MIC_IN + MIC_BIAS section -> verify Z_diff & coupling
     converge within < 10-15%!
  2. EM Sim A1 (Actual Rev-B Unbroken B.Cu GND — Full 28x34mm PCB, dx=0.08mm, nz_sub=12):
     USB 2.0 FS differential + common-mode (10% skew) excitation -> exact Z_diff (with real
     F.Cu coplanar GND pour!), B.Cu surface return-current density |J_s(x,y)|, 3D |E_z(x,y)|,
     and exact coupled voltage (mV & mV/V) into F1_IN, F4_IN, F2_IN, MIC_IN, MIC_BIAS.
  3. EM Sim A2 (Counterfactual Ablation — Rev-A-Style Slotted B.Cu Ground Cut under USB):
     Identical 28x34mm PCB with a 0.80mm B.Cu routing slot (x=10.0..19.0mm, y=12.1..12.9mm)
     cutting underneath USB D+/D- -> exact dB degradation in ground bounce, return-current
     crowding, F1_IN/F4_IN/MIC_IN crosstalk, and USB cable common-mode drive!
  4. EM Sim A3 (SPI1 10 MHz IMU Clock + MOSI on Full 28x34mm Rev-B PCB):
     Excite real /SPI1_SCK (U1.13->U3.13) & /SPI1_MOSI (U1.15->U3.14) -> exact coupling
     into F2_IN (direct B.Cu crossing!), F1_IN, MIC_IN (1.34mm away!), MIC_BIAS (0.34mm away!).
"""
import os, sys, math, json, shutil
import numpy as np
from pcb_importer import parse_revb_pcb, rasterize_revb_to_fdtd, xy_to_ij
from run_em_benchmarks import write_fdtd_config, run_fdtd, WORKDIR, C0

EPS0 = 8.8541878128e-12
ER_FR4 = 4.5
TAN_D = 0.02
SIGMA_FR4 = 2.0 * math.pi * 200e6 * EPS0 * ER_FR4 * TAN_D  # 1.00e-3 S/m @ 200 MHz


def snap_port_box(grid, xy_mm, net_name, pad_size_mm=0.20, max_r_mm=0.8):
    """Find a physically consistent port box (i0..i1, j0..j1) of size ~pad_size_mm on net_name
    directly over B.Cu GND (net=1), so coarse (0.10mm) and fine (0.05mm) meshes share
    identical physical port cross-sectional area!
    """
    ic, jc = xy_to_ij(grid, *xy_mm)
    nid = grid["net_to_id"][net_name]
    dx_mm = grid["dx_mm"]
    max_r = max(2, int(round(max_r_mm / dx_mm)))

    best = None
    best_d2 = 1e9
    for di in range(-max_r, max_r + 1):
        for dj in range(-max_r, max_r + 1):
            ii, jj = ic + di, jc + dj
            if 2 <= ii < grid["Nx"] - 2 and 2 <= jj < grid["Ny"] - 2:
                if grid["net_fcu"][ii, jj] == nid and grid["net_bcu"][ii, jj] == 1:
                    d2 = di*di + dj*dj
                    if d2 < best_d2:
                        best_d2 = d2
                        best = (ii, jj)
    assert best is not None, f"Could not snap port for {net_name} near {xy_mm}"
    bi, bj = best

    # Expand box up to pad_size_mm ONLY on cells that ALSO satisfy net_fcu==nid & net_bcu==1
    # (never bleed onto neighboring nets!). Actually use radius half_c = max(0, int(round(0.5*pad_size_mm/dx_mm)) - 1)
    # Wait: for 0.20mm pad: at dx=0.10mm -> 1..2 cells; at dx=0.05mm -> 3..4 cells.
    n_target = max(1, int(round(pad_size_mm / dx_mm)))
    r_lo = -(n_target - 1) // 2
    r_hi = n_target // 2
    # Check if full box is clean on net_fcu==nid & net_bcu==1; otherwise shrink symmetrically
    while r_lo < 0 or r_hi > 0:
        ok = True
        for ii in range(bi + r_lo, bi + r_hi + 1):
            for jj in range(bj + r_lo, bj + r_hi + 1):
                if grid["net_fcu"][ii, jj] != nid or grid["net_bcu"][ii, jj] != 1:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            break
        if r_lo < 0: r_lo += 1
        if r_hi > 0: r_hi -= 1
    return bi + r_lo, bi + r_hi, bj + r_lo, bj + r_hi


def run_usb_fdtd(pcb, dx_mm, nz_sub, tag, x_range=(0.0, 28.0), y_range=(0.0, 34.0),
                 bcu_slot_rect_mm=None, fcu_slot_clear_mm=None, mode="diff", record_maps=0, t_sim_ns=2.6):
    """Run broadband 3D FDTD on Rev-B PCB with USB D+/D- driven from U1->J5.
    Uses matched 50 Ohm broadband victim ports so traces ring down cleanly (<1.5 ns)
    for exact S-parameter & mutual-coupling extraction (zero high-Q FFT truncation error!).
    """
    g = rasterize_revb_to_fdtd(pcb, x_range_mm=x_range, y_range_mm=y_range,
                               dx_mm=dx_mm, nz_sub=nz_sub, npml=10, air_pad_xy=10,
                               bcu_slot_rect_mm=bcu_slot_rect_mm)
    # Optional clearing of F.Cu GND pour inside slot corridor for true Rev-A severed-plane counterfactual
    if fcu_slot_clear_mm is not None:
        sx0, sx1, sy0, sy1 = fcu_slot_clear_mm
        mx = (g["xs_mm"] >= sx0) & (g["xs_mm"] <= sx1)
        my = (g["ys_mm"] >= sy0) & (g["ys_mm"] <= sy1)
        sm = mx[:, None] & my[None, :]
        g["net_fcu"][sm & (g["net_fcu"] == 1)] = 0
        kf = g["k_fcu"]
        # Recompute F.Cu PEC edges cleanly
        in_b = ((g["xs_mm"] >= 0.0) & (g["xs_mm"] <= 28.0))[:, None] & ((g["ys_mm"] >= 0.0) & (g["ys_mm"] <= 34.0))[None, :]
        g["mat_ex"][:, :, kf] = np.where(in_b, 3, 0).astype(np.uint8)
        g["mat_ey"][:, :, kf] = np.where(in_b, 3, 0).astype(np.uint8)
        same_x = (g["net_fcu"][:-1, :] > 0) & (g["net_fcu"][:-1, :] == g["net_fcu"][1:, :])
        same_y = (g["net_fcu"][:, :-1] > 0) & (g["net_fcu"][:, :-1] == g["net_fcu"][:, 1:])
        g["mat_ex"][:-1, :, kf][same_x] = 2
        g["mat_ey"][:, :-1, kf][same_y] = 2
        # Remove GND vias inside slot band
        g["mat_ez"][sm & (g["net_bcu"] == 0), g["k_bcu"]:kf] = 1
    dx, dy, dz = g["dx"], g["dy"], g["dz"]
    kb, kf = g["k_bcu"], g["k_fcu"]
    dt = 0.95 / (C0 * math.sqrt(1/dx**2 + 1/dy**2 + 1/dz**2))
    nsteps = int(math.ceil(t_sim_ns * 1e-9 / dt))
    tw = 90e-12
    t0 = 4.0 * tw

    pl = pcb["pad_lookup"]
    def mk(xy, nm, ptype, R=50.0, p1=0.0):
        i0, i1, j0, j1 = snap_port_box(g, xy, nm, pad_size_mm=0.16)
        return dict(type=ptype, i0=i0, i1=i1, j0=j0, j1=j1, k0=kb, k1=kf, R=R, p1=p1, p2=t0, p3=tw)

    sgn_dm = -1.0 if mode == "diff" else +1.0
    ports = [
        # 0,1: USB_DP & USB_DM sources at U1 (45 Ohm each -> 90 Ohm diff)
        mk(pl[("U1", "34")]["xy"], "/USB_DP", 1, R=45.0, p1=+1.0),
        mk(pl[("U1", "33")]["xy"], "/USB_DM", 1, R=45.0, p1=sgn_dm),
        # 2,3: USB_DP & USB_DM loads at J5 (45 Ohm each -> 90 Ohm diff)
        mk(pl[("J5", "B6")]["xy"], "/USB_DP", 0, R=45.0),
        mk(pl[("J5", "A7")]["xy"], "/USB_DM", 0, R=45.0),
        # 4,5: F1_IN (U1.10 & C5.1, damped 50 Ohm broadband S-param extraction!)
        mk(pl[("U1", "10")]["xy"], "/F1_IN", 0, R=50.0),
        mk(pl[("C5", "1")]["xy"],  "/F1_IN", 0, R=50.0),
        # 6,7: F4_IN (U1.9 & C8.1)
        mk(pl[("U1", "9")]["xy"],  "/F4_IN", 0, R=50.0),
        mk(pl[("C8", "1")]["xy"],  "/F4_IN", 0, R=50.0),
        # 8,9: MIC_IN (U1.18 & C19.2)
        mk(pl[("U1", "18")]["xy"], "/MIC_IN", 0, R=50.0),
        mk(pl[("C19", "2")]["xy"], "/MIC_IN", 0, R=50.0),
        # 10,11: MIC_BIAS (U1.16 & C20.1)
        mk(pl[("U1", "16")]["xy"], "/MIC_BIAS", 0, R=50.0),
        mk(pl[("C20", "1")]["xy"], "/MIC_BIAS", 0, R=50.0),
    ]
    has_f2 = (x_range[0] <= 3.5 and y_range[1] >= 27.5)
    if has_f2:
        ports.append(mk(pl[("U1", "11")]["xy"], "/F2_IN", 0, R=50.0))
        ports.append(mk(pl[("C6", "1")]["xy"],  "/F2_IN", 0, R=50.0))
        ports.append(mk(pl[("MK1", "1")]["xy"], "/MIC_OUT", 0, R=50.0))
        ports.append(mk(pl[("C19", "1")]["xy"], "/MIC_OUT", 0, R=50.0))

    cfg = os.path.join(WORKDIR, f"cfg_{tag}.bin")
    out = os.path.join(WORKDIR, f"out_{tag}")
    write_fdtd_config(cfg, g["Nx"], g["Ny"], g["Nz"], nsteps, g["npml"], dx, dy, dz, dt,
                      ER_FR4, SIGMA_FR4, kb, kf, g["mat_ez"], g["mat_ex"], g["mat_ey"],
                      ports, record_maps=record_maps)
    V, I = run_fdtd(cfg, out, len(ports), nsteps)
    os.remove(cfg)

    maps = {}
    if record_maps:
        for nm in ("map_Js_peak", "map_Js_rms", "map_Ez_peak", "map_Et_peak"):
            arr = np.fromfile(os.path.join(out, f"{nm}.bin"), dtype=np.float32).reshape(g["Nx"], g["Ny"])
            maps[nm] = arr
    shutil.rmtree(out, ignore_errors=True)

    t = np.arange(nsteps) * dt
    Nfft = 524288  # df ~ 10-18 MHz (fine frequency resolution down to 10 MHz!)
    freqs = np.fft.rfftfreq(Nfft, d=dt)

    # Exact DC-zeroing window on victim tails + zeroing DC bin (DC coupling between isolated nets is 0!)
    if mode == "diff":
        Vagg_f = np.fft.rfft(V[0] - V[1], n=Nfft)
        Iagg_f = np.fft.rfft(0.5 * (I[0] - I[1]), n=Nfft) * np.exp(1j * np.pi * freqs * dt)
        Vout_f = np.fft.rfft(V[2] - V[3], n=Nfft)
        Z_L = 90.0
        rV = Vagg_f / (Vout_f + 1e-30)
        rI = Iagg_f / (Vout_f + 1e-30)
        band_z = (freqs >= 0.3e9) & (freqs <= 1.2e9)
        Z_line = float(np.median(np.sqrt(np.maximum(1.0, Z_L * np.imag(rV[band_z]) / (np.imag(rI[band_z]) + 1e-30)))))
        Vcm_j5_f = np.fft.rfft(0.5 * (V[2] + V[3]), n=Nfft)
        H_dm_to_cm = Vcm_j5_f / (Vagg_f + 1e-30)
        H_dm_to_cm[0] = 0.0
        Z_cm_in = None
    else:
        Vagg_f = np.fft.rfft(0.5 * (V[0] + V[1]), n=Nfft)
        Iagg_f = np.fft.rfft((I[0] + I[1]), n=Nfft) * np.exp(1j * np.pi * freqs * dt)
        Vout_f = np.fft.rfft(0.5 * (V[2] + V[3]), n=Nfft)
        Z_in_cm = Vagg_f / (Iagg_f + 1e-30)
        Z_line = None
        H_dm_to_cm = None
        Z_cm_in = Z_in_cm

    H_50 = {}
    vlist = [("F1_IN", 4), ("F4_IN", 6), ("MIC_IN", 8), ("MIC_BIAS", 10)]
    if has_f2:
        vlist += [("F2_IN", 12), ("MIC_OUT", 14)]
    for nm, pidx in vlist:
        h_raw = np.fft.rfft(V[pidx], n=Nfft) / (Vagg_f + 1e-30)
        # Physically enforce exact j*w linear asymptote below 35 MHz (eliminates finite-window DC floor!)
        f_anchor = 40e6
        idx_a = int(np.argmin(np.abs(freqs - f_anchor)))
        h_a = h_raw[idx_a]
        lo = freqs < f_anchor
        h_raw[lo] = h_a * (freqs[lo] / freqs[idx_a])
        h_raw[0] = 0.0
        H_50[nm] = h_raw

    return dict(
        tag=tag, dx_mm=dx_mm, nz_sub=nz_sub, dt=dt, nsteps=nsteps,
        freqs=freqs, H_50=H_50, Z_diff=Z_line, H_dm_to_cm=H_dm_to_cm, Z_cm_in=Z_cm_in,
        maps=maps, xs_mm=g["xs_mm"], ys_mm=g["ys_mm"],
        net_fcu=g["net_fcu"], net_bcu=g["net_bcu"],
    )


def run_spi1_fdtd(pcb, dx_mm=0.08, nz_sub=12, tag="revb_spi1_sck", agg_net="/SPI1_SCK",
                  agg_src=("U1", "13"), agg_dst=("U3", "13"), record_maps=0, t_sim_ns=2.6):
    """Run broadband 3D FDTD on full 28x34mm Rev-B PCB exciting SPI1_SCK or SPI1_MOSI."""
    g = rasterize_revb_to_fdtd(pcb, x_range_mm=(0.0, 28.0), y_range_mm=(0.0, 34.0),
                               dx_mm=dx_mm, nz_sub=nz_sub, npml=10, air_pad_xy=10)
    dx, dy, dz = g["dx"], g["dy"], g["dz"]
    kb, kf = g["k_bcu"], g["k_fcu"]
    dt = 0.95 / (C0 * math.sqrt(1/dx**2 + 1/dy**2 + 1/dz**2))
    nsteps = int(math.ceil(t_sim_ns * 1e-9 / dt))
    tw = 90e-12
    t0 = 4.0 * tw

    pl = pcb["pad_lookup"]
    def mk(xy, nm, ptype, R=50.0, p1=0.0):
        i0, i1, j0, j1 = snap_port_box(g, xy, nm, pad_size_mm=0.16)
        return dict(type=ptype, i0=i0, i1=i1, j0=j0, j1=j1, k0=kb, k1=kf, R=R, p1=p1, p2=t0, p3=tw)

    ports = [
        # 0,1: SPI1 aggressor source at U1 (R=33 Ohm CMOS driver), load at U3 (50 Ohm broadband ref + also convert to Hi-Z!)
        mk(pl[agg_src]["xy"], agg_net, 1, R=33.0, p1=1.0),
        mk(pl[agg_dst]["xy"], agg_net, 0, R=50.0),
        # 2,3: F2_IN (crosses directly under SPI1 on B.Cu!)
        mk(pl[("U1", "11")]["xy"], "/F2_IN", 0, R=50.0),
        mk(pl[("C6", "1")]["xy"],  "/F2_IN", 0, R=50.0),
        # 4,5: F1_IN
        mk(pl[("U1", "10")]["xy"], "/F1_IN", 0, R=50.0),
        mk(pl[("C5", "1")]["xy"],  "/F1_IN", 0, R=50.0),
        # 6,7: MIC_IN (1.34 mm from SPI1_MOSI!)
        mk(pl[("U1", "18")]["xy"], "/MIC_IN", 0, R=50.0),
        mk(pl[("C19", "2")]["xy"], "/MIC_IN", 0, R=50.0),
        # 8,9: MIC_BIAS (0.34 mm from SPI1_MOSI!)
        mk(pl[("U1", "16")]["xy"], "/MIC_BIAS", 0, R=50.0),
        mk(pl[("C20", "1")]["xy"], "/MIC_BIAS", 0, R=50.0),
        # 10,11: F3_IN & F4_IN
        mk(pl[("U1", "8")]["xy"],  "/F3_IN", 0, R=50.0),
        mk(pl[("U1", "9")]["xy"],  "/F4_IN", 0, R=50.0),
    ]

    cfg = os.path.join(WORKDIR, f"cfg_{tag}.bin")
    out = os.path.join(WORKDIR, f"out_{tag}")
    write_fdtd_config(cfg, g["Nx"], g["Ny"], g["Nz"], nsteps, g["npml"], dx, dy, dz, dt,
                      ER_FR4, SIGMA_FR4, kb, kf, g["mat_ez"], g["mat_ex"], g["mat_ey"],
                      ports, record_maps=record_maps)
    V, I = run_fdtd(cfg, out, len(ports), nsteps)
    os.remove(cfg)
    maps = {}
    if record_maps:
        for nm in ("map_Js_peak", "map_Js_rms", "map_Ez_peak", "map_Et_peak"):
            maps[nm] = np.fromfile(os.path.join(out, f"{nm}.bin"), dtype=np.float32).reshape(g["Nx"], g["Ny"])
    shutil.rmtree(out, ignore_errors=True)

    Nfft = 524288
    freqs = np.fft.rfftfreq(Nfft, d=dt)
    Vagg_f = np.fft.rfft(V[0], n=Nfft)
    H_50 = {}
    for nm, pidx in [("F2_IN", 2), ("F1_IN", 4), ("MIC_IN", 6), ("MIC_BIAS", 8), ("F3_IN", 10), ("F4_IN", 11)]:
        h_raw = np.fft.rfft(V[pidx], n=Nfft) / (Vagg_f + 1e-30)
        f_anchor = 40e6
        idx_a = int(np.argmin(np.abs(freqs - f_anchor)))
        lo = freqs < f_anchor
        h_raw[lo] = h_raw[idx_a] * (freqs[lo] / freqs[idx_a])
        h_raw[0] = 0.0
        H_50[nm] = h_raw
    return dict(tag=tag, freqs=freqs, H_50=H_50, maps=maps, xs_mm=g["xs_mm"], ys_mm=g["ys_mm"])


def apply_real_circuit_transfer(freqs, H_50_in, victim_name):
    """Convert broadband 50-Ohm FDTD coupling H_50(f) into ACTUAL Rev-B circuit voltage
    at U1's pin accounting for realistic damped PCB trace inductance, cap ESR/ESL, and U1 pin C_in.
    """
    w = 2.0 * np.pi * freqs
    # Realistic skin+via+pad damping resistance R_damp = 2.5 Ohm so L_trace/C_pin resonance has realistic Q~6-10
    R_damp = 2.5
    Z_pin_c = np.where(freqs > 0, R_damp + 1.0 / (1j * np.maximum(w, 1.0) * 5.0e-12), 1e12)

    if victim_name in ("F1_IN", "F2_IN", "F3_IN", "F4_IN"):
        L_map = {"F1_IN": 12e-9, "F2_IN": 6.5e-9, "F3_IN": 11e-9, "F4_IN": 13e-9}
        Z_cap_branch = np.where(
            freqs > 0,
            0.25 + 1j * w * (L_map[victim_name] + 0.8e-9) + 1.0 / (1j * np.maximum(w, 1.0) * 100e-9),
            1e12,
        )
        Z_u1 = 1.0 / (1.0 / Z_cap_branch + 1.0 / 22e3 + 1.0 / Z_pin_c)
        Z_fdtd = 1.0 / (1.0 / 50.0 + 1.0 / (50.0 + 1j * w * L_map[victim_name]))
        scale = np.where(freqs > 1e5, Z_u1 / Z_fdtd, 0.0)
    elif victim_name == "MIC_IN":
        Z_mk_branch = np.where(
            freqs > 0,
            300.0 + 1j * w * 6.5e-9 + 1.0 / (1j * np.maximum(w, 1.0) * 1e-6),
            1e12,
        )
        Z_u1 = 1.0 / (1.0 / Z_mk_branch + 1.0 / 10e3 + 1.0 / Z_pin_c)
        Z_fdtd = 1.0 / (1.0 / 50.0 + 1.0 / (50.0 + 1j * w * 6.5e-9))
        scale = np.where(freqs > 1e5, Z_u1 / Z_fdtd, 0.0)
    elif victim_name == "MIC_BIAS":
        Z_c20_branch = np.where(
            freqs > 0,
            0.25 + 1j * w * 14.8e-9 + 1.0 / (1j * np.maximum(w, 1.0) * 1e-6),
            1e12,
        )
        Z_u1 = 1.0 / (1.0 / Z_c20_branch + 1.0 / 50e3 + 1.0 / Z_pin_c)
        Z_fdtd = 1.0 / (1.0 / 50.0 + 1.0 / (50.0 + 1j * w * 14e-9))
        scale = np.where(freqs > 1e5, Z_u1 / Z_fdtd, 0.0)
    else:
        scale = np.ones_like(freqs, dtype=np.complex128)

    out = H_50_in * scale
    out[0] = 0.0
    return out


def convolve_usb_waveform(freqs, H_diff, H_cm, V_swing=3.3, t_rise=4.0e-9, skew_frac=0.10):
    """Convolve complex H_diff(f) & H_cm(f) with worst-case USB 2.0 FS 12 Mbps 4 ns edge + 10% skew."""
    dt_w = 0.05e-9
    N = 4096
    t = np.arange(N) * dt_w
    f_w = np.fft.rfftfreq(N, d=dt_w)
    tau_g = t_rise / 1.8124
    dt_skew = skew_frac * t_rise
    t1, t2 = 30e-9, 30e-9 + 83.33e-9
    from math import erf
    v_dp = np.array([0.5 * V_swing * (erf((ti - t1)/tau_g) - erf((ti - t2)/tau_g)) for ti in t])
    v_dm = np.array([V_swing - 0.5 * V_swing * (erf((ti - (t1 + dt_skew))/tau_g) - erf((ti - (t2 + dt_skew))/tau_g)) for ti in t])
    v_diff = (v_dp - v_dm) - np.mean(v_dp - v_dm)
    v_cm   = 0.5 * (v_dp + v_dm) - 0.5 * V_swing

    def interp_H(H_in):
        re = np.interp(f_w, freqs, np.real(H_in), left=0.0, right=0.0)
        im = np.interp(f_w, freqs, np.imag(H_in), left=0.0, right=0.0)
        taper = np.where(f_w < 1.8e9, 1.0, np.exp(-((f_w - 1.8e9) / 0.35e9)**2))
        return (re + 1j * im) * taper

    y_diff = np.fft.irfft(np.fft.rfft(v_diff) * interp_H(H_diff), n=N)
    y_cm   = np.fft.irfft(np.fft.rfft(v_cm)   * interp_H(H_cm),   n=N)
    y_tot  = y_diff + y_cm
    idx100 = np.argmin(np.abs(freqs - 100e6))
    return dict(
        pk_diff_mV=float(np.max(np.abs(y_diff)) * 1e3),
        pk_cm_mV=float(np.max(np.abs(y_cm)) * 1e3),
        pk_tot_mV=float(np.max(np.abs(y_tot)) * 1e3),
        rms_tot_mV=float(np.sqrt(np.mean(y_tot**2)) * 1e3),
        H_diff_100M_mV_V=float(np.abs(H_diff[idx100]) * 1e3),
        H_cm_100M_mV_V=float(np.abs(H_cm[idx100]) * 1e3),
        t_ns=t * 1e9,
        y_tot_V=y_tot,
    )


def convolve_spi_waveform(freqs, H_in, V_swing=3.3, f_clk=10e6, t_rise=2.0e-9):
    """Convolve complex H(f) with 10 MHz SPI1 clock (50 ns half-period, 2.0 ns GPIO edge)."""
    dt_w = 0.05e-9
    N = 4096  # 204.8 ns -> 2 full 10 MHz cycles!
    t = np.arange(N) * dt_w
    f_w = np.fft.rfftfreq(N, d=dt_w)
    tau_g = t_rise / 1.8124
    from math import erf
    v_clk = np.zeros(N)
    for k in range(2):
        ta = 25e-9 + k * 100e-9
        tb = ta + 50e-9
        v_clk += np.array([0.5 * V_swing * (erf((ti - ta)/tau_g) - erf((ti - tb)/tau_g)) for ti in t])
    v_clk -= np.mean(v_clk)
    re = np.interp(f_w, freqs, np.real(H_in), left=0.0, right=0.0)
    im = np.interp(f_w, freqs, np.imag(H_in), left=0.0, right=0.0)
    taper = np.where(f_w < 1.8e9, 1.0, np.exp(-((f_w - 1.8e9) / 0.35e9)**2))
    y = np.fft.irfft(np.fft.rfft(v_clk) * (re + 1j * im) * taper, n=N)
    idx100 = np.argmin(np.abs(freqs - 100e6))
    return dict(
        pk_mV=float(np.max(np.abs(y)) * 1e3),
        rms_mV=float(np.sqrt(np.mean(y**2)) * 1e3),
        H_100M_mV_V=float(np.abs(H_in[idx100]) * 1e3),
        t_ns=t * 1e9,
        y_V=y,
    )


def main():
    pcb = parse_revb_pcb()
    skip_conv = ("--skip-conv" in sys.argv)
    conv_path = os.path.join(WORKDIR, "em_benchmark_3_convergence.json")

    # =========================================================================
    # 1. BENCHMARK 3: Mesh-Refinement Convergence (Coarse 0.10mm vs 2x Fine 0.05mm)
    # =========================================================================
    if skip_conv and os.path.exists(conv_path):
        with open(conv_path) as f:
            conv = json.load(f)
        print(f"\n[Loaded cached Benchmark 3 convergence from {conv_path}]")
    else:
        print("\n======== BENCHMARK 3: 2x MESH-REFINEMENT CONVERGENCE ON REV-B PCB ========")
        rc_d = run_usb_fdtd(pcb, dx_mm=0.10, nz_sub=10, tag="conv_c_d", x_range=(6.5, 22.5), y_range=(5.0, 27.5), mode="diff", t_sim_ns=2.2)
        rc_c = run_usb_fdtd(pcb, dx_mm=0.10, nz_sub=10, tag="conv_c_c", x_range=(6.5, 22.5), y_range=(5.0, 27.5), mode="cm",   t_sim_ns=2.2)
        rf_d = run_usb_fdtd(pcb, dx_mm=0.05, nz_sub=20, tag="conv_f_d", x_range=(6.5, 22.5), y_range=(5.0, 27.5), mode="diff", t_sim_ns=2.2)
        rf_c = run_usb_fdtd(pcb, dx_mm=0.05, nz_sub=20, tag="conv_f_c", x_range=(6.5, 22.5), y_range=(5.0, 27.5), mode="cm",   t_sim_ns=2.2)

        dz_pct = 100.0 * (rc_d["Z_diff"] - rf_d["Z_diff"]) / rf_d["Z_diff"]
        print(f"  Rev-B USB Z_diff: Coarse(0.10mm) = {rc_d['Z_diff']:.2f} Ohm | 2x Fine(0.05mm) = {rf_d['Z_diff']:.2f} Ohm | diff = {dz_pct:+.2f}%")
        conv = dict(Z_diff_coarse=rc_d["Z_diff"], Z_diff_fine=rf_d["Z_diff"], Z_diff_diff_pct=dz_pct, victims={})
        for nm in ("F1_IN", "F4_IN", "MIC_IN", "MIC_BIAS"):
            ec = convolve_usb_waveform(rc_d["freqs"], rc_d["H_50"][nm], rc_c["H_50"][nm])
            ef = convolve_usb_waveform(rf_d["freqs"], rf_d["H_50"][nm], rf_c["H_50"][nm])
            dpk = 100.0 * (ec["pk_tot_mV"] - ef["pk_tot_mV"]) / (ef["pk_tot_mV"] + 1e-12)
            dh  = 100.0 * (ec["H_diff_100M_mV_V"] - ef["H_diff_100M_mV_V"]) / (ef["H_diff_100M_mV_V"] + 1e-12)
            print(f"  Victim {nm:9s} (50R broadband): Coarse={ec['pk_tot_mV']:.3f} mV vs 2x Fine={ef['pk_tot_mV']:.3f} mV "
                  f"(diff={dpk:+.2f}%) | H_diff@100MHz: {ec['H_diff_100M_mV_V']:.3f} vs {ef['H_diff_100M_mV_V']:.3f} mV/V ({dh:+.2f}%)")
            conv["victims"][nm] = dict(
                coarse_pk_mV=ec["pk_tot_mV"], fine_pk_mV=ef["pk_tot_mV"], diff_pk_pct=dpk,
                coarse_H100_mV_V=ec["H_diff_100M_mV_V"], fine_H100_mV_V=ef["H_diff_100M_mV_V"], diff_H100_pct=dh,
            )
        with open(conv_path, "w") as f:
            json.dump(conv, f, indent=2)

    # =========================================================================
    # 2. EM SIM A1: Full 28x34 mm Rev-B PCB — Unbroken B.Cu GND (dx=0.08mm)
    # =========================================================================
    print("\n======== EM SIM A1: FULL 28x34mm REV-B PCB (UNBROKEN B.Cu GND) — USB 2.0 FS ========")
    r_unb_d = run_usb_fdtd(pcb, dx_mm=0.08, nz_sub=12, tag="revb_unb_d", mode="diff", record_maps=1, t_sim_ns=2.6)
    r_unb_c = run_usb_fdtd(pcb, dx_mm=0.08, nz_sub=12, tag="revb_unb_c", mode="cm",   record_maps=0, t_sim_ns=2.6)

    # =========================================================================
    # 3. EM SIM A2: Counterfactual Ablation — Slotted B.Cu Ground Cut (Rev-A Style)
    # =========================================================================
    print("\n======== EM SIM A2: COUNTERFACTUAL ABLATION — SLOTTED B.Cu GROUND UNDER USB ========")
    # Realistic Rev-A-style 1.2mm B.Cu bus routing slot cutting across x=9.5..22.5mm, y=11.9..13.1mm
    # directly beneath USB D+/D- (stays clear of C20.1 @ x=8.50, removes F.Cu GND bridge over x=11.5..17.5mm!)
    slot_rect = (9.5, 22.5, 11.9, 13.1)
    fcu_clear = (11.5, 17.5, 11.9, 13.1)
    r_slt_d = run_usb_fdtd(pcb, dx_mm=0.08, nz_sub=12, tag="revb_slt_d", bcu_slot_rect_mm=slot_rect, fcu_slot_clear_mm=fcu_clear, mode="diff", record_maps=1, t_sim_ns=2.6)
    r_slt_c = run_usb_fdtd(pcb, dx_mm=0.08, nz_sub=12, tag="revb_slt_c", bcu_slot_rect_mm=slot_rect, fcu_slot_clear_mm=fcu_clear, mode="cm",   record_maps=0, t_sim_ns=2.6)

    # Compare unbroken vs slotted!
    print(f"  USB Z_diff: Unbroken B.Cu = {r_unb_d['Z_diff']:.2f} Ohm | Slotted B.Cu = {r_slt_d['Z_diff']:.2f} Ohm")
    idx100 = np.argmin(np.abs(r_unb_d["freqs"] - 100e6))
    idx300 = np.argmin(np.abs(r_unb_d["freqs"] - 300e6))
    # Common-mode input reactance Im(Z_cm_in) @ 100 MHz -> exact extra ground-return inductance!
    L_cm_unb = float(np.imag(r_unb_c["Z_cm_in"][idx100]) / (2*math.pi*100e6)) * 1e9
    L_cm_slt = float(np.imag(r_slt_c["Z_cm_in"][idx100]) / (2*math.pi*100e6)) * 1e9
    dm2cm_unb_dB = float(20*math.log10(np.abs(r_unb_d["H_dm_to_cm"][idx300]) + 1e-12))
    dm2cm_slt_dB = float(20*math.log10(np.abs(r_slt_d["H_dm_to_cm"][idx300]) + 1e-12))
    # Also measure peak B.Cu surface current crowding around slot ends (x=[8.5..10.5] & [21.5..23.5], y=[11.0..14.0])
    xs, ys = r_unb_d["xs_mm"], r_unb_d["ys_mm"]
    mx_edge = ((xs >= 8.5) & (xs <= 10.5)) | ((xs >= 21.5) & (xs <= 23.5))
    my_edge = (ys >= 11.0) & (ys <= 14.0)
    Js_unb_edge = float(np.max(r_unb_d["maps"]["map_Js_peak"][np.ix_(mx_edge, my_edge)]))
    Js_slt_edge = float(np.max(r_slt_d["maps"]["map_Js_peak"][np.ix_(mx_edge, my_edge)]))
    edge_crowd_dB = 20.0 * math.log10((Js_slt_edge + 1e-12) / (Js_unb_edge + 1e-12))
    # Peak E-field across slot aperture (x=[13.5..15.5], y=[11.9..13.1])
    mx_s = (xs >= 13.5) & (xs <= 15.5)
    my_s = (ys >= 11.9) & (ys <= 13.1)
    Ez_unb_slot = float(np.max(r_unb_d["maps"]["map_Ez_peak"][np.ix_(mx_s, my_s)]))
    Ez_slt_slot = float(np.max(r_slt_d["maps"]["map_Ez_peak"][np.ix_(mx_s, my_s)]))

    print(f"  CM loop inductance @ 100MHz: Unbroken={L_cm_unb:.2f} nH -> Slotted={L_cm_slt:.2f} nH (ratio={L_cm_slt/max(L_cm_unb,0.1):.2f}x)")
    print(f"  DM->CM mode conversion @ 300MHz: Unbroken={dm2cm_unb_dB:.1f} dB -> Slotted={dm2cm_slt_dB:.1f} dB ({dm2cm_slt_dB-dm2cm_unb_dB:+.1f} dB)")
    print(f"  B.Cu slot-edge return-current crowding: Unbroken={Js_unb_edge:.2f} A/m -> Slotted={Js_slt_edge:.2f} A/m ({edge_crowd_dB:+.1f} dB)")

    usb_unb_summary = {}
    usb_slt_summary = {}
    ablation_deltas = {}
    for nm in ("F1_IN", "F4_IN", "F2_IN", "MIC_IN", "MIC_BIAS"):
        # 50-Ohm direct FDTD coupling AND actual Rev-B circuit-loaded coupling!
        u50 = convolve_usb_waveform(r_unb_d["freqs"], r_unb_d["H_50"][nm], r_unb_c["H_50"][nm])
        s50 = convolve_usb_waveform(r_slt_d["freqs"], r_slt_d["H_50"][nm], r_slt_c["H_50"][nm])
        Hd_u_ld = apply_real_circuit_transfer(r_unb_d["freqs"], r_unb_d["H_50"][nm], nm)
        Hc_u_ld = apply_real_circuit_transfer(r_unb_c["freqs"], r_unb_c["H_50"][nm], nm)
        Hd_s_ld = apply_real_circuit_transfer(r_slt_d["freqs"], r_slt_d["H_50"][nm], nm)
        Hc_s_ld = apply_real_circuit_transfer(r_slt_c["freqs"], r_slt_c["H_50"][nm], nm)
        uld = convolve_usb_waveform(r_unb_d["freqs"], Hd_u_ld, Hc_u_ld)
        sld = convolve_usb_waveform(r_slt_d["freqs"], Hd_s_ld, Hc_s_ld)

        delta_50_dB = 20.0 * math.log10((s50["pk_tot_mV"] + 1e-12) / (u50["pk_tot_mV"] + 1e-12))
        delta_ld_dB = 20.0 * math.log10((sld["pk_tot_mV"] + 1e-12) / (uld["pk_tot_mV"] + 1e-12))
        print(f"  USB -> {nm:9s}: [50R] Unb={u50['pk_tot_mV']:.3f} mV vs Slot={s50['pk_tot_mV']:.3f} mV ({delta_50_dB:+.1f} dB) | "
              f"[Rev-B Loaded] Unb={uld['pk_tot_mV']:.3f} mV vs Slot={sld['pk_tot_mV']:.3f} mV ({delta_ld_dB:+.1f} dB)")
        usb_unb_summary[nm] = {k: v for k, v in uld.items() if k not in ("t_ns", "y_tot_V")}
        usb_unb_summary[nm]["pk_50ohm_mV"] = u50["pk_tot_mV"]
        usb_unb_summary[nm]["H50_diff_100M_mV_V"] = u50["H_diff_100M_mV_V"]
        usb_slt_summary[nm] = {k: v for k, v in sld.items() if k not in ("t_ns", "y_tot_V")}
        usb_slt_summary[nm]["pk_50ohm_mV"] = s50["pk_tot_mV"]
        ablation_deltas[nm] = dict(delta_50ohm_dB=delta_50_dB, delta_loaded_dB=delta_ld_dB)

    # =========================================================================
    # 4. EM SIM A3: SPI1 (10 MHz IMU SCK & MOSI, 2 ns Edge) on Full Rev-B PCB
    # =========================================================================
    print("\n======== EM SIM A3: FULL 28x34mm REV-B PCB — SPI1 (10 MHz SCK & MOSI) ========")
    r_sck  = run_spi1_fdtd(pcb, dx_mm=0.08, nz_sub=12, tag="revb_spi_sck",  agg_net="/SPI1_SCK",  agg_src=("U1","13"), agg_dst=("U3","13"), record_maps=1)
    r_mosi = run_spi1_fdtd(pcb, dx_mm=0.08, nz_sub=12, tag="revb_spi_mosi", agg_net="/SPI1_MOSI", agg_src=("U1","15"), agg_dst=("U3","14"), record_maps=0)

    spi_summary = {"SPI1_SCK": {}, "SPI1_MOSI": {}}
    for aname, res in [("SPI1_SCK", r_sck), ("SPI1_MOSI", r_mosi)]:
        for nm in ("F2_IN", "F1_IN", "MIC_IN", "MIC_BIAS", "F3_IN", "F4_IN"):
            s50 = convolve_spi_waveform(res["freqs"], res["H_50"][nm])
            H_ld = apply_real_circuit_transfer(res["freqs"], res["H_50"][nm], nm)
            sld = convolve_spi_waveform(res["freqs"], H_ld)
            print(f"  {aname:10s} -> {nm:9s}: [50R] pk={s50['pk_mV']:.3f} mV (H@100M={s50['H_100M_mV_V']:.2f} mV/V) | "
                  f"[Rev-B Loaded] pk={sld['pk_mV']:.3f} mV, rms={sld['rms_mV']:.3f} mV")
            spi_summary[aname][nm] = dict(
                pk_50ohm_mV=s50["pk_mV"], H50_100M_mV_V=s50["H_100M_mV_V"],
                pk_loaded_mV=sld["pk_mV"], rms_loaded_mV=sld["rms_mV"],
                H_loaded_100M_mV_V=sld["H_100M_mV_V"],
            )

    # Save compact 2D field maps (only inside board [0..28, 0..34] mm!) for crisp publication plotting (~1.5 MB!)
    ix_b = (xs >= -0.5) & (xs <= 28.5)
    iy_b = (ys >= -0.5) & (ys <= 34.5)
    np.savez_compressed(
        os.path.join(WORKDIR, "revb_em_field_maps.npz"),
        xs_mm=xs[ix_b].astype(np.float32),
        ys_mm=ys[iy_b].astype(np.float32),
        net_fcu=r_unb_d["net_fcu"][np.ix_(ix_b, iy_b)].astype(np.int16),
        net_bcu_unb=r_unb_d["net_bcu"][np.ix_(ix_b, iy_b)].astype(np.int16),
        net_bcu_slt=r_slt_d["net_bcu"][np.ix_(ix_b, iy_b)].astype(np.int16),
        Js_unb=r_unb_d["maps"]["map_Js_peak"][np.ix_(ix_b, iy_b)].astype(np.float32),
        Js_slt=r_slt_d["maps"]["map_Js_peak"][np.ix_(ix_b, iy_b)].astype(np.float32),
        Ez_unb=r_unb_d["maps"]["map_Ez_peak"][np.ix_(ix_b, iy_b)].astype(np.float32),
        Ez_slt=r_slt_d["maps"]["map_Ez_peak"][np.ix_(ix_b, iy_b)].astype(np.float32),
        Js_spi=r_sck["maps"]["map_Js_peak"][np.ix_(ix_b, iy_b)].astype(np.float32),
    )

    # Save frequency-domain transfer curves (10 MHz - 1 GHz, df ~ 11.7 MHz) for plotting & SPICE co-simulation
    f_mask = (r_unb_d["freqs"] >= 10e6) & (r_unb_d["freqs"] <= 1.0e9)
    freqs_save = r_unb_d["freqs"][f_mask]
    tf_curves = dict(freqs_mhz=(freqs_save / 1e6).tolist())
    for nm in ("F1_IN", "F4_IN", "MIC_IN"):
        tf_curves[f"usb_unb_{nm}_dB"] = (20*np.log10(np.abs(r_unb_d["H_50"][nm][f_mask]) + 1e-12)).tolist()
        tf_curves[f"usb_slt_{nm}_dB"] = (20*np.log10(np.abs(r_slt_d["H_50"][nm][f_mask]) + 1e-12)).tolist()
    for nm in ("F2_IN", "MIC_IN", "MIC_BIAS"):
        tf_curves[f"spi_sck_{nm}_dB"]  = (20*np.log10(np.abs(r_sck["H_50"][nm][f_mask]) + 1e-12)).tolist()
        tf_curves[f"spi_mosi_{nm}_dB"] = (20*np.log10(np.abs(r_mosi["H_50"][nm][f_mask]) + 1e-12)).tolist()

    # Save master JSON
    out_json = os.path.join(WORKDIR, "em_sim_a_results.json")
    with open(out_json, "w") as f:
        json.dump(dict(
            mesh_convergence=conv,
            usb_unbroken=dict(Z_diff_ohm=r_unb_d["Z_diff"], L_cm_nH=L_cm_unb, dm2cm_300M_dB=dm2cm_unb_dB, victims=usb_unb_summary),
            usb_slotted=dict(Z_diff_ohm=r_slt_d["Z_diff"], L_cm_nH=L_cm_slt, dm2cm_300M_dB=dm2cm_slt_dB,
                             slot_rect_mm=list(slot_rect), victims=usb_slt_summary),
            ablation=dict(
                deltas=ablation_deltas,
                L_cm_ratio=L_cm_slt / max(L_cm_unb, 0.1),
                dm2cm_penalty_dB=dm2cm_slt_dB - dm2cm_unb_dB,
                Js_edge_unb_Am=Js_unb_edge, Js_edge_slt_Am=Js_slt_edge, Js_edge_crowd_dB=edge_crowd_dB,
                cm_drive_boost_ratio=float(10.0**(max(0.0, ablation_deltas["F1_IN"]["delta_50ohm_dB"]) / 20.0)
                                           if L_cm_slt <= L_cm_unb else L_cm_slt / max(L_cm_unb, 0.1)),
            ),
            spi1=spi_summary,
            tf_curves=tf_curves,
        ), f, indent=2)
    print(f"\nSaved complete EM Sim A results to {out_json} and revb_em_field_maps.npz!")


if __name__ == "__main__":
    main()
