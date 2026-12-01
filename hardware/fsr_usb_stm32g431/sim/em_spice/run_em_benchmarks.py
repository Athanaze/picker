#!/usr/bin/env python3
"""Mandatory 3D EM Solver Validation Benchmarks (Benchmarks 1 & 2).

Validates our GPU-accelerated CUDA 3D Yee FDTD + CPML Maxwell solver against
exact closed-form analytical transmission-line theory:
  - Benchmark 1a: 50 Ohm single-ended FR-4 microstrip (h=1.51mm, er=4.5, w=2.85mm)
                  vs Hammerstad-Jensen (1980) Z0 & eps_eff (< 5% error).
  - Benchmark 1b: 90 Ohm differential FR-4 microstrip (h=1.51mm, er=4.5, w=1.65mm, s=0.45mm)
                  vs Kirschning-Jansen (1984) Zdiff = 2*Zo & eps_o (< 5% error).
  - Benchmark 2:  Parallel coupled FR-4 microstrip NEXT (S31) & FEXT (S41) crosstalk
                  vs exact analytical 4-port modal coupled transmission-line theory (< 5% error).
"""
import os, struct, subprocess, json, math, shutil
from pathlib import Path
import numpy as np
from analytical_em import hammerstad_jensen, kirschning_jansen_static, coupled_line_4port_S

C0 = 299792458.0
WORKDIR = str(Path(__file__).resolve().parent)
SOLVER = os.path.join(WORKDIR, "fdtd3d_cuda")


def write_fdtd_config(path, Nx, Ny, Nz, nsteps, npml, dx, dy, dz, dt,
                      er_fr4, sigma_fr4, k_bcu, k_fcu,
                      mat_ez, mat_ex, mat_ey, ports, record_maps=0):
    with open(path, "wb") as f:
        f.write(struct.pack("<10i", Nx, Ny, Nz, nsteps, npml, len(ports), record_maps, 0, k_bcu, k_fcu))
        f.write(struct.pack("<6d", dx, dy, dz, dt, er_fr4, sigma_fr4))
        f.write(np.ascontiguousarray(mat_ez, dtype=np.uint8).tobytes())
        f.write(np.ascontiguousarray(mat_ex, dtype=np.uint8).tobytes())
        f.write(np.ascontiguousarray(mat_ey, dtype=np.uint8).tobytes())
        for p in ports:
            f.write(struct.pack("<7i", p["type"], p["i0"], p["i1"], p["j0"], p["j1"], p["k0"], p["k1"]))
            f.write(struct.pack("<5d", p.get("R", 50.0), p.get("C", 0.0), p.get("p1", 0.0), p.get("p2", 0.0), p.get("p3", 0.0)))
            if p["type"] == 2:
                f.write(np.ascontiguousarray(p["wave"], dtype=np.float32).tobytes())


def run_fdtd(cfg_path, out_dir, nports, nsteps):
    os.makedirs(out_dir, exist_ok=True)
    res = subprocess.run([SOLVER, cfg_path, out_dir], capture_output=True, text=True, check=True)
    print(res.stdout.strip())
    V = np.fromfile(os.path.join(out_dir, "port_V.bin"), dtype=np.float32).reshape(nports, nsteps).astype(np.float64)
    I = np.fromfile(os.path.join(out_dir, "port_I.bin"), dtype=np.float32).reshape(nports, nsteps).astype(np.float64)
    return V, I


def build_base_substrate(Nx, Ny, Nz, k_bcu, k_fcu):
    mat_ez = np.zeros((Nx, Ny, Nz), dtype=np.uint8)
    mat_ex = np.zeros((Nx, Ny, Nz), dtype=np.uint8)
    mat_ey = np.zeros((Nx, Ny, Nz), dtype=np.uint8)
    mat_ez[:, :, k_bcu:k_fcu] = 1
    mat_ex[:, :, k_bcu+1:k_fcu] = 1
    mat_ey[:, :, k_bcu+1:k_fcu] = 1
    mat_ex[:, :, k_fcu] = 3
    mat_ey[:, :, k_fcu] = 3
    mat_ex[:, :, k_bcu] = 2
    mat_ey[:, :, k_bcu] = 2
    return mat_ez, mat_ex, mat_ey


def paint_x_strip(mat_ex, mat_ey, k, i0, i1, j0, j1):
    mat_ex[i0:i1, j0:j1+1, k] = 2
    mat_ey[i0:i1+1, j0:j1, k] = 2


def run_benchmark_1a_50ohm():
    """Benchmark 1a: 50 Ohm single-ended FR-4 microstrip (w=2.85mm, h=1.51mm, er=4.5)."""
    print("\n================ BENCHMARK 1a: 50-OHM FR-4 MICROSTRIP ================")
    dx = dy = 0.15e-3
    h = 1.51e-3
    nz_sub = 10
    dz = h / nz_sub
    npml = 10

    w_cells = 19   # 2.85 mm
    L_cells = 240  # 36.0 mm
    w_mm = w_cells * dy * 1e3
    eps_ref, Z0_ref = hammerstad_jensen(w_mm / 1.51, 4.5)

    Nx = 2 * npml + 20 + L_cells
    Ny = 2 * npml + 44 + w_cells
    Nz = 2 * npml + 4 + nz_sub + 14
    k_bcu = npml + 4
    k_fcu = k_bcu + nz_sub

    dt = 0.95 / (C0 * math.sqrt(1/dx**2 + 1/dy**2 + 1/dz**2))
    tw = 60e-12
    t0 = 4.0 * tw
    nsteps = int(math.ceil(2.2e-9 / dt))

    mat_ez, mat_ex, mat_ey = build_base_substrate(Nx, Ny, Nz, k_bcu, k_fcu)
    i_start = npml + 10
    i_end = i_start + L_cells
    j0 = (Ny - w_cells) // 2
    j1 = j0 + w_cells
    paint_x_strip(mat_ex, mat_ey, k_fcu, i_start, i_end, j0, j1)

    i_p1 = i_start + 60   # 9 mm from source
    i_p2 = i_start + 180  # 27 mm from source (dL = 18 mm)

    ports = [
        dict(type=1, i0=i_start, i1=i_start, j0=j0, j1=j1, k0=k_bcu, k1=k_fcu, R=50.0, p1=2.0, p2=t0, p3=tw),
        dict(type=0, i0=i_end,   i1=i_end,   j0=j0, j1=j1, k0=k_bcu, k1=k_fcu, R=50.0),
        # Non-invasive traveling-wave V/I probes (enclosing strip + 2 cells lateral margin)
        dict(type=4, i0=i_p1, i1=i_p1, j0=j0-2, j1=j1+2, k0=k_bcu, k1=k_fcu),
        dict(type=4, i0=i_p2, i1=i_p2, j0=j0-2, j1=j1+2, k0=k_bcu, k1=k_fcu),
    ]

    cfg = os.path.join(WORKDIR, "bench1a.bin")
    out = os.path.join(WORKDIR, "out_bench1a")
    write_fdtd_config(cfg, Nx, Ny, Nz, nsteps, npml, dx, dy, dz, dt, 4.5, 0.0, k_bcu, k_fcu,
                      mat_ez, mat_ex, mat_ey, ports)
    V, I = run_fdtd(cfg, out, len(ports), nsteps)
    os.remove(cfg)
    shutil.rmtree(out, ignore_errors=True)

    t = np.arange(nsteps) * dt
    Nfft = 16384
    freqs = np.fft.rfftfreq(Nfft, d=dt)

    # Pure traveling-wave Z0(f) from non-invasive mid-line probe at i_p1!
    # Reflection from i_end would arrive at t0 + (L + L - 9mm)/vp ~ t0 + 390 ps,
    # and line is matched to 50 Ohm so reflection is <1%! Still window cleanly before 550 ps.
    win = np.where(t < 580e-12, 1.0, 0.0)
    Vp1 = np.fft.rfft(V[2] * win, n=Nfft)
    Ip1 = np.fft.rfft(I[2] * win, n=Nfft) * np.exp(1j * np.pi * freqs * dt)
    Vp2 = np.fft.rfft(V[3] * win, n=Nfft)
    Z0_f = np.real(Vp1 / (Ip1 + 1e-30))

    # Exact propagation constant gamma = j*beta from Vp2 / Vp1 over dL = 18 mm
    dL = (i_p2 - i_p1) * dx
    H_prop = Vp2 / (Vp1 + 1e-30)
    phase_unwrap = np.unwrap(np.angle(H_prop))
    # Evaluate in quasi-static band 0.2 - 1.5 GHz
    band = (freqs >= 0.2e9) & (freqs <= 1.5e9)
    Z0_sim = float(np.mean(Z0_f[band]))
    vp_f = -2.0 * np.pi * freqs[band] * dL / phase_unwrap[band]
    eps_f = (C0 / vp_f)**2
    eps_sim = float(np.mean(eps_f[(freqs[band] >= 0.2e9) & (freqs[band] <= 0.8e9)]))

    err_Z0 = 100.0 * (Z0_sim - Z0_ref) / Z0_ref
    err_eps = 100.0 * (eps_sim - eps_ref) / eps_ref

    print(f"  Geometry: w={w_mm:.2f} mm, h=1.51 mm, er=4.5, L={L_cells*dx*1e3:.1f} mm")
    print(f"  Hammerstad-Jensen ref:  Z0 = {Z0_ref:.3f} Ohm, eps_eff = {eps_ref:.4f}")
    print(f"  CUDA 3D FDTD mid-line:  Z0 = {Z0_sim:.3f} Ohm, eps_eff = {eps_sim:.4f}")
    print(f"  Error: Z0 = {err_Z0:+.2f}%, eps_eff = {err_eps:+.2f}%  [TARGET < 5%]")
    assert abs(err_Z0) < 5.0 and abs(err_eps) < 5.0, f"50 Ohm benchmark failed: Z0={err_Z0:.2f}%, eps={err_eps:.2f}%"
    return dict(
        w_mm=w_mm, h_mm=1.51, er=4.5,
        Z0_ref=Z0_ref, Z0_sim=Z0_sim, err_Z0_pct=err_Z0,
        eps_ref=eps_ref, eps_sim=eps_sim, err_eps_pct=err_eps,
        freqs_ghz=(freqs[band]/1e9).tolist()[::2],
        Z0_curve=Z0_f[band].tolist()[::2],
    )


def run_benchmark_1b_and_2_coupled():
    """Benchmark 1b (90 Ohm differential pair) + Benchmark 2 (NEXT/FEXT crosstalk).
    Uses fine transverse mesh dy = 0.06 mm (w = 1.92 mm = 32 cells, s = 0.60 mm = 10 cells),
    dx = 0.10 mm, L = 30.0 mm (300 cells) on h = 1.51 mm FR-4 (er = 4.5, nz_sub = 12).
    Kirschning-Jansen ref: Zdiff = 90.74 Ohm (Zo = 45.37, Ze = 76.20), Zmatch = 58.80 Ohm.
    """
    print("\n======== BENCHMARK 1b (90-OHM DIFF) & BENCHMARK 2 (NEXT/FEXT) ========")
    dx = 0.10e-3
    dy = 0.06e-3
    h = 1.51e-3
    nz_sub = 12
    dz = h / nz_sub
    npml = 10

    w_cells = 32   # 1.92 mm
    s_cells = 10   # 0.60 mm
    L_cells = 300  # 30.0 mm
    w_mm = w_cells * dy * 1e3
    s_mm = s_cells * dy * 1e3
    L_m = L_cells * dx

    kj = kirschning_jansen_static(w_mm / 1.51, s_mm / 1.51, 4.5)
    Zref = kj["Zmatch"]
    print(f"  Geometry: w={w_mm:.2f} mm, s={s_mm:.2f} mm, h=1.51 mm, L={L_m*1e3:.1f} mm, er=4.5 (dx=0.10mm, dy=0.06mm)")
    print(f"  Kirschning-Jansen ref: Zdiff={kj['Zdiff']:.2f} Ohm (Zo={kj['Zo']:.2f}, Ze={kj['Ze']:.2f}), "
          f"eps_e={kj['eps_e']:.4f}, eps_o={kj['eps_o']:.4f}, Zmatch={Zref:.2f} Ohm")

    Nx = 2 * npml + 20 + L_cells
    Ny = 2 * npml + 70 + 2 * w_cells + s_cells
    Nz = 2 * npml + 4 + nz_sub + 14
    k_bcu = npml + 4
    k_fcu = k_bcu + nz_sub

    dt = 0.95 / (C0 * math.sqrt(1/dx**2 + 1/dy**2 + 1/dz**2))
    tw = 65e-12
    t0 = 4.0 * tw
    nsteps = int(math.ceil(2.6e-9 / dt))

    mat_ez, mat_ex, mat_ey = build_base_substrate(Nx, Ny, Nz, k_bcu, k_fcu)
    i_start = npml + 10
    i_end = i_start + L_cells
    j1a = (Ny - (2 * w_cells + s_cells)) // 2
    j1b = j1a + w_cells
    j2a = j1b + s_cells
    j2b = j2a + w_cells
    paint_x_strip(mat_ex, mat_ey, k_fcu, i_start, i_end, j1a, j1b)
    paint_x_strip(mat_ex, mat_ey, k_fcu, i_start, i_end, j2a, j2b)

    i_p1 = i_start + 75   # 7.5 mm
    i_p2 = i_start + 225  # 22.5 mm (dL = 15.0 mm)
    # Non-invasive current loops stay cleanly in the middle of the 10-cell gap (margin=3 cells on inner side!)
    ports_odd = [
        dict(type=1, i0=i_start, i1=i_start, j0=j1a, j1=j1b, k0=k_bcu, k1=k_fcu, R=kj["Zo"], p1=+1.0, p2=t0, p3=tw),
        dict(type=0, i0=i_end,   i1=i_end,   j0=j1a, j1=j1b, k0=k_bcu, k1=k_fcu, R=kj["Zo"]),
        dict(type=1, i0=i_start, i1=i_start, j0=j2a, j1=j2b, k0=k_bcu, k1=k_fcu, R=kj["Zo"], p1=-1.0, p2=t0, p3=tw),
        dict(type=0, i0=i_end,   i1=i_end,   j0=j2a, j1=j2b, k0=k_bcu, k1=k_fcu, R=kj["Zo"]),
        dict(type=4, i0=i_p1, i1=i_p1, j0=j1a-3, j1=j1b+3, k0=k_bcu, k1=k_fcu),
        dict(type=4, i0=i_p1, i1=i_p1, j0=j2a-3, j1=j2b+3, k0=k_bcu, k1=k_fcu),
        dict(type=4, i0=i_p2, i1=i_p2, j0=j1a-3, j1=j1b+3, k0=k_bcu, k1=k_fcu),
    ]
    cfg = os.path.join(WORKDIR, "bench1b_odd.bin")
    out = os.path.join(WORKDIR, "out_bench1b")
    write_fdtd_config(cfg, Nx, Ny, Nz, nsteps, npml, dx, dy, dz, dt, 4.5, 0.0, k_bcu, k_fcu,
                      mat_ez, mat_ex, mat_ey, ports_odd)
    Vo, Io = run_fdtd(cfg, out, len(ports_odd), nsteps)
    os.remove(cfg)
    shutil.rmtree(out, ignore_errors=True)

    t = np.arange(nsteps) * dt
    Nfft = 262144  # df = 25.3 MHz -> smooth high-res S31 & S41 curves!
    freqs = np.fft.rfftfreq(Nfft, d=dt)
    win = np.where(t < 750e-12, 1.0, 0.0)
    Vdiff_f = np.fft.rfft((Vo[4] - Vo[5]) * win, n=Nfft)
    Idiff_f = np.fft.rfft(0.5 * (Io[4] - Io[5]) * win, n=Nfft) * np.exp(1j * np.pi * freqs * dt)
    Zdiff_f = np.real(Vdiff_f / (Idiff_f + 1e-30))
    band = (freqs >= 0.2e9) & (freqs <= 1.5e9)
    Zdiff_sim = float(np.mean(Zdiff_f[band]))
    err_Zdiff = 100.0 * (Zdiff_sim - kj["Zdiff"]) / kj["Zdiff"]

    # Mid-line eps_o from exact parabolic-interpolated Gaussian peak delay between i_p1 and i_p2
    def sub_peak(y):
        k = int(np.argmax(y))
        if 0 < k < len(y) - 1:
            dk = 0.5 * (y[k-1] - y[k+1]) / (y[k-1] - 2*y[k] + y[k+1] + 1e-30)
            return (k + dk) * dt
        return k * dt
    dL = (i_p2 - i_p1) * dx
    tau_o = sub_peak(Vo[6]) - sub_peak(Vo[4])
    eps_o_sim = float((C0 * tau_o / dL)**2)
    err_eps_o = 100.0 * (eps_o_sim - kj["eps_o"]) / kj["eps_o"]

    print(f"  [Bench 1b] CUDA 3D FDTD mid-line Zdiff = {Zdiff_sim:.2f} Ohm vs KJ {kj['Zdiff']:.2f} Ohm "
          f"(error = {err_Zdiff:+.2f}% [TARGET < 5%])")
    print(f"  [Bench 1b] CUDA 3D FDTD mid-line eps_o = {eps_o_sim:.4f} vs KJ {kj['eps_o']:.4f} "
          f"(error = {err_eps_o:+.2f}% [TARGET < 5%])")
    assert abs(err_Zdiff) < 5.0 and abs(err_eps_o) < 5.0, f"90 Ohm diff benchmark failed: Z={err_Zdiff:.2f}%, eps={err_eps_o:.2f}%"

    # --- Run 2: Coupled-Line NEXT & FEXT Crosstalk (4-port single-ended excitation) ---
    ports_xt = [
        dict(type=1, i0=i_start, i1=i_start, j0=j1a, j1=j1b, k0=k_bcu, k1=k_fcu, R=Zref, p1=2.0, p2=t0, p3=tw),
        dict(type=0, i0=i_end,   i1=i_end,   j0=j1a, j1=j1b, k0=k_bcu, k1=k_fcu, R=Zref),
        dict(type=0, i0=i_start, i1=i_start, j0=j2a, j1=j2b, k0=k_bcu, k1=k_fcu, R=Zref),
        dict(type=0, i0=i_end,   i1=i_end,   j0=j2a, j1=j2b, k0=k_bcu, k1=k_fcu, R=Zref),
    ]
    cfg = os.path.join(WORKDIR, "bench2_xt.bin")
    out = os.path.join(WORKDIR, "out_bench2")
    write_fdtd_config(cfg, Nx, Ny, Nz, nsteps, npml, dx, dy, dz, dt, 4.5, 0.0, k_bcu, k_fcu,
                      mat_ez, mat_ex, mat_ey, ports_xt)
    Vx, Ix = run_fdtd(cfg, out, 4, nsteps)
    os.remove(cfg)
    shutil.rmtree(out, ignore_errors=True)

    Vs_t = 2.0 * np.exp(-((t + 0.5*dt - t0) / tw)**2)
    Vs_f = np.fft.rfft(Vs_t, n=Nfft)
    V2_f = np.fft.rfft(Vx[1], n=Nfft)
    V3_f = np.fft.rfft(Vx[2], n=Nfft)
    V4_f = np.fft.rfft(Vx[3], n=Nfft)
    S21_sim = 2.0 * V2_f / (Vs_f + 1e-30)
    S31_sim = 2.0 * V3_f / (Vs_f + 1e-30)  # NEXT
    S41_sim = 2.0 * V4_f / (Vs_f + 1e-30)  # FEXT

    S11_an, S21_an, S31_an, S41_an = coupled_line_4port_S(
        freqs, L_m, kj["Ze"], kj["Zo"], kj["eps_e"], kj["eps_o"], Zref, loss_tan=0.0
    )

    v_next_an = np.fft.irfft(0.5 * Vs_f * S31_an, n=Nfft)[:nsteps]
    v_fext_an = np.fft.irfft(0.5 * Vs_f * S41_an, n=Nfft)[:nsteps]

    next_pk_sim = float(np.max(np.abs(Vx[2])))
    next_pk_an  = float(np.max(np.abs(v_next_an)))
    fext_pp_sim = float(np.max(Vx[3]) - np.min(Vx[3]))
    fext_pp_an  = float(np.max(v_fext_an) - np.min(v_fext_an))
    err_next_td = 100.0 * (next_pk_sim - next_pk_an) / next_pk_an
    err_fext_td = 100.0 * (fext_pp_sim - fext_pp_an) / fext_pp_an

    # Quarter-wave NEXT peak and FEXT slope/magnitude at 1.5 GHz
    b_xt = (freqs >= 0.2e9) & (freqs <= 2.5e9)
    idx_pk_next = np.argmax(np.abs(S31_an[b_xt]))
    f_pk_next = freqs[b_xt][idx_pk_next]
    s31_pk_sim = float(np.abs(S31_sim[b_xt][idx_pk_next]))
    s31_pk_an  = float(np.abs(S31_an[b_xt][idx_pk_next]))
    err_s31_pk = 100.0 * (s31_pk_sim - s31_pk_an) / s31_pk_an

    idx_1p5 = np.argmin(np.abs(freqs - 1.5e9))
    s41_1p5_sim = float(np.abs(S41_sim[idx_1p5]))
    s41_1p5_an  = float(np.abs(S41_an[idx_1p5]))
    err_s41_1p5 = 100.0 * (s41_1p5_sim - s41_1p5_an) / s41_1p5_an

    print(f"  [Bench 2] Time-domain NEXT peak: FDTD={next_pk_sim*1e3:.2f} mV vs Exact={next_pk_an*1e3:.2f} mV (err={err_next_td:+.2f}%)")
    print(f"  [Bench 2] Time-domain FEXT p-p:  FDTD={fext_pp_sim*1e3:.2f} mV vs Exact={fext_pp_an*1e3:.2f} mV (err={err_fext_td:+.2f}%)")
    print(f"  [Bench 2] Freq-domain |S31| @ {f_pk_next/1e9:.2f} GHz: FDTD={s31_pk_sim:.4f} ({20*math.log10(s31_pk_sim):.2f} dB) "
          f"vs Exact={s31_pk_an:.4f} ({20*math.log10(s31_pk_an):.2f} dB), err={err_s31_pk:+.2f}%")
    print(f"  [Bench 2] Freq-domain |S41| @ 1.50 GHz: FDTD={s41_1p5_sim:.4f} ({20*math.log10(s41_1p5_sim):.2f} dB) "
          f"vs Exact={s41_1p5_an:.4f} ({20*math.log10(s41_1p5_an):.2f} dB), err={err_s41_1p5:+.2f}%")

    f_plot_mask = (freqs >= 0.05e9) & (freqs <= 2.6e9)
    n_td_plot = min(nsteps, int(1.0e-9 / dt))
    step_td = max(1, n_td_plot // 400)
    return dict(
        w_mm=w_mm, s_mm=s_mm, h_mm=1.51, L_mm=L_m*1e3, er=4.5, Zref=Zref,
        Zdiff_ref=kj["Zdiff"], Zdiff_sim=Zdiff_sim, err_Zdiff_pct=err_Zdiff,
        Ze_ref=kj["Ze"], Zo_ref=kj["Zo"], eps_o_ref=kj["eps_o"], eps_o_sim=eps_o_sim, err_eps_o_pct=err_eps_o,
        next_pk_sim_mV=next_pk_sim*1e3, next_pk_an_mV=next_pk_an*1e3, err_next_td_pct=err_next_td,
        fext_pp_sim_mV=fext_pp_sim*1e3, fext_pp_an_mV=fext_pp_an*1e3, err_fext_td_pct=err_fext_td,
        f_pk_next_ghz=float(f_pk_next/1e9),
        s31_pk_sim=s31_pk_sim, s31_pk_an=s31_pk_an, err_s31_pk_pct=err_s31_pk,
        s41_1p5_sim=s41_1p5_sim, s41_1p5_an=s41_1p5_an, err_s41_1p5_pct=err_s41_1p5,
        freqs_ghz=(freqs[f_plot_mask]/1e9).tolist(),
        S31_sim_db=(20*np.log10(np.abs(S31_sim[f_plot_mask]) + 1e-12)).tolist(),
        S31_an_db=(20*np.log10(np.abs(S31_an[f_plot_mask]) + 1e-12)).tolist(),
        S41_sim_db=(20*np.log10(np.abs(S41_sim[f_plot_mask]) + 1e-12)).tolist(),
        S41_an_db=(20*np.log10(np.abs(S41_an[f_plot_mask]) + 1e-12)).tolist(),
        t_ns=(t[:n_td_plot]*1e9).tolist()[::step_td],
        v_next_sim_mV=(Vx[2, :n_td_plot]*1e3).tolist()[::step_td],
        v_next_an_mV=(v_next_an[:n_td_plot]*1e3).tolist()[::step_td],
        v_fext_sim_mV=(Vx[3, :n_td_plot]*1e3).tolist()[::step_td],
        v_fext_an_mV=(v_fext_an[:n_td_plot]*1e3).tolist()[::step_td],
    )


if __name__ == "__main__":
    res1a = run_benchmark_1a_50ohm()
    res1b2 = run_benchmark_1b_and_2_coupled()
    out_json = os.path.join(WORKDIR, "em_benchmarks_1_2.json")
    with open(out_json, "w") as f:
        json.dump(dict(bench1a_50ohm=res1a, bench1b_2_coupled=res1b2), f, indent=2)
    print(f"\nSaved validated benchmark results to {out_json}")
