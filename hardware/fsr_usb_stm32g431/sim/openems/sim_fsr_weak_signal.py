#!/usr/bin/env python3
"""Model 3 — End-to-End FSR400B Weak-Signal Pressure Reception & ZTS6216 Mic `ngspice-47` Co-Simulation.

Directly answers:
  "Are the FSR400B pressure signals too weak, and can Rev-B2 cleanly process ultra-light
   raspberry contact (2 g - 10 N) under full on-board PCB + external servo harness EMI?"

Couples the ACTUAL full-wave 3D `openEMS`-extracted S-parameters from:
  - Model 1 (`revb2_pcb_12port.s12p` & `openems_pcb_results.json`):
      USB 2.0 FS (12 Mbps, 4 ns edge, 10% skew) + SPI1 (10 MHz, MEDIUM 8 ns & VERY_HIGH 2 ns)
      + inter-FSR isolation S_{Fi,Fj}
  - Model 2 (`openems_harness_results.json`):
      12 cm FSR400B vs SCS0009 servo (20 kHz PWM 6 V / 0.5 A, 1 Mbps UART bus 5 V, 8 MHz brush arc)
      for untwisted parallel vs helical twisted pairs (16.7 tw/m ~15 tw/m, 100 tw/m = 1 turn/cm,
      and 100 tw/m + 6 mm JST-GH pigtail; plus upper-bound 28 cm loose untwisted loop check!)

into exact `ngspice-47` transient/AC/noise simulations of the production Rev-B2 analog path:
  - FSR400B path: +3.3 V (XC6206P332MR, 0.15R + C2/C3/C13) -> R11-R14 (220 Ohm) -> FSR400B(F)
                  -> R7-R10 (22 kOhm +-1%) || C5-C8 (100 nF X7R, 88 nF eff + ESR/ESL)
                  -> STM32G431 12-bit ADC1 (C_ADC=5 pF, R_AIN=1.2 kOhm, single-shot vs 4x & 16x OSR)
  - Full force sweep: 0 g, 2 g (0.02 N), 5 g (0.05 N), 10 g (0.10 N), 20 g (0.20 N),
                      50 g (0.50 N), 200 g (2 N), 1000 g (10 N)
    evaluating BOTH bare unpreloaded FSR400B AND mild 20 g TPU-dome preloaded FSR400B!
  - Hand-swappable 0603 pull-down R7-R10 trade study: 10 kOhm vs 22 kOhm (default) vs 47 kOhm vs 100 kOhm.
  - Genuinely weak ZTS6216 analog mic (~1-10 mV AC -> R23 1 kOhm / C21 10 nF -> C19 1 uF
    -> OPAMP3 -15x/-31x -> ADC2 256 kSPS + 129-tap 8x FIR -> 32 kHz) driven by openEMS
    S_{MIC_RAW, USB/SPI} and S_{MIC_IN, USB/SPI}!

Outputs:
  - Standalone runnable `.cir` netlists (`revb2_fsr_weak_signal.cir`, `revb2_mic_openems_emi.cir`)
  - Structured results JSON (`openems_fsr_weak_signal_results.json`).
"""
import json
import math
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import skrf as rf
from scipy import signal

SIM_DIR = Path(__file__).resolve().parent
EM_SPICE_DIR = SIM_DIR.parent / "em_spice"

VDD = 3.30
ADC_BITS = 12
ADC_FS = 4095.0
LSB_V = VDD / ADC_FS        # 805.86 uV
LSB_UV = LSB_V * 1e6        # 805.86 uV
R_LIM = 220.0               # R11-R14 220 Ohm short limiter
C_FILT_EFF = 88e-9          # C5-C8 100 nF 0603 X7R derated @ DC bias
K_B = 1.380649e-23
T_K = 300.0

# STM32G431 DS12589 Table 67 ADC1 noise parameters (single-shot 12-bit, f_ADC=42.5 MHz):
#   Quantization: 1/sqrt(12) = 0.2887 LSB_rms (232.6 uV_rms)
#   Intrinsic ADC analog/comparator noise (typ ENOB = 11.2 bits -> SINAD = 69.2 dB -> total 0.506 LSB_rms):
#     sigma_adc_int = sqrt(0.506^2 - 0.2887^2) = 0.4155 LSB_rms (334.8 uV_rms)
#   INL = +-1.5 LSB typ, DNL = +-0.8 LSB typ (static calibration absorbed by fsr-hand calibrate; dynamic floor = sigma_adc)
SIGMA_QUANT_LSB = 1.0 / math.sqrt(12.0)   # 0.2887 LSB
SIGMA_ADC_INT_LSB = 0.4155                # 0.4155 LSB (334.8 uV_rms)

# Interlink FSR400B (PDS-10004-C + hardware/docs/media/src/fsr400_data.py GRAPH_RF):
# Exact digitized force-resistance anchor points from 0 g to 1000 g (10 N).
# Note: Nominal bare FSR400B mechanical break-over ("actuation force") is ~20 g (0.2 N);
# below 20 g, a bare sensor is in its steep high-MOhm contact turn-on knee, whereas mild
# ~20 g TPU fingertip dome preload biases the sensor into its continuous active slope!
FORCE_SWEEP_POINTS = [
    # (force_g, force_N, R_bare_ohm, regime_label)
    (0.0,    0.00, 10_000_000.0, "Idle / open (>10 MOhm)"),
    (2.0,    0.02,  3_000_000.0, "Ultra-light graze (bare turn-on knee)"),
    (5.0,    0.05,  1_000_000.0, "Feather contact (sub-actuation)"),
    (10.0,   0.10,    400_000.0, "Light brush (near actuation)"),
    (20.0,   0.20,    180_000.0, "Soft ripe berry touch (actuation knee)"),
    (50.0,   0.50,     37_700.0, "Typical gentle berry grasp"),
    (200.0,  2.00,      8_700.0, "Firm pick / stem detachment pull"),
    (1000.0, 10.00,     2_600.0, "Max grip / hard press"),
]

# Log-log piecewise curve for continuous R_FSR(F) interpolation (F in grams > 0)
_F_ANCHORS = np.array([0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 26.0, 30.0, 50.0, 100.0, 200.0, 500.0, 1000.0])
_R_ANCHORS = np.array([8.0e6, 5.2e6, 3.0e6, 1.0e6, 4.0e5, 1.8e5, 1.8e5, 7.1e4, 3.77e4, 1.55e4, 8.7e3, 4.2e3, 2.6e3])
# Monotone smooth version for interpolation (20g=180k, 30g=71k, 50g=37.7k...)
_F_MONO = np.array([0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 50.0, 100.0, 200.0, 500.0, 1000.0])
_R_MONO = np.array([9.5e6, 7.5e6, 5.0e6, 3.0e6, 1.0e6, 4.0e5, 1.8e5, 7.1e4, 3.77e4, 1.55e4, 8.7e3, 4.2e3, 2.6e3])


def r_fsr_bare(force_g: float) -> float:
    if force_g <= 0.0:
        return 10_000_000.0
    lf = math.log10(max(force_g, 0.2))
    lr = float(np.interp(lf, np.log10(_F_MONO), np.log10(_R_MONO)))
    return 10.0 ** lr


def r_fsr_preloaded(delta_force_g: float, preload_g: float = 20.0) -> float:
    """FSR400B resistance with mild TPU fingertip dome mechanical preload (tare = preload_g)."""
    return r_fsr_bare(preload_g + max(delta_force_g, 0.0))


def run_ngspice(cir_path: Path) -> str:
    res = subprocess.run(["ngspice", "-b", str(cir_path)], cwd=str(SIM_DIR), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ngspice failed on {cir_path.name}:\n{res.stderr[-1500:]}\n{res.stdout[-1500:]}")
    return res.stdout


def load_wrdata(path: Path, ncols: int) -> np.ndarray:
    rows = []
    with open(path) as f:
        for line in f:
            s = line.strip()
            if not s or s[0].isalpha() or s.startswith("*") or s.startswith("#"):
                continue
            vals = [float(x) for x in s.split()]
            if len(vals) >= ncols:
                rows.append(vals[:ncols])
    return np.array(rows, dtype=np.float64)


def extract_pcb_edge_transients_from_openems():
    """Convolve ACTUAL openEMS revb2_pcb_12port.s12p S-parameters with real digital driver edges
    to obtain exact openEMS-derived PCB coupled peak/RMS interference voltages on F1..F4, MIC_RAW, MIC_IN!
    """
    ntw = rf.Network(str(SIM_DIR / "revb2_pcb_12port.s12p"))
    freqs = ntw.f  # Hz (20 MHz .. 1.5 GHz)
    S = ntw.s      # (Nf, 12, 12), Z0 = 50 Ohm

    def convolve_edge(S_50_curve, V_swing, t_rise_s, victim_is_cap_shunted=True, c_pin_pF=4.0, l_tr_nH=12.0):
        """Convert openEMS 50-Ohm S_v,agg(f) to exact time-domain edge spike at MCU ADC pin!

        On the actual Rev-B2 board, the 50-Ohm openEMS coupling S_50(f) arises from reactive
        mutual capacitance Cm & mutual inductance Lm (|S_50| ~ w * tau_c in 20-300 MHz).
        At the MCU pin (Z_load(f) = 1/(j*w*C_pin) || (j*w*L_tr + 1/(j*w*C_filt))):
          - For a capacitive/inductive victim port driven via Z0=50 Ohm Norton source,
            V_pin(f) = 2 * S_50(f) * (Z_load / (Z_load + 50)) * V_edge(f).
          - Note: for FSR channels, C_filt = 88 nF shunts the far end (<0.05 Ohm at >50 MHz)
            leaving trace inductance L_tr = 12 nH || C_pin = 4 pF (resonating at ~700 MHz, |Z_load| ~ 8-40 Ohm in 100-500 MHz).
          - For MIC_IN (PB2, after C19), high-Z OPAMP3 input (10 kOhm || 4 pF) gives |Z_load/(Z_load+50)| -> ~1.0
            (so V_pin ~ 2 * S_50 * V_edge, matching the 2x open-circuit voltage doubling of a high-Z CMOS input!).
        """
        # Build fine uniform FFT grid up to 4 GHz (df = 5 MHz -> T = 200 ns window)
        Nfft = 4096
        dt = 1.25e-10  # 125 ps -> f_nyq = 4 GHz
        f_fft = np.fft.rfftfreq(Nfft, d=dt)

        # Interpolate real & imag parts of openEMS S_50(f), enforcing exact linear j*w -> 0 below 20 MHz
        s_re = np.interp(f_fft, freqs, np.real(S_50_curve), left=0.0, right=0.0)
        s_im = np.interp(f_fft, freqs, np.imag(S_50_curve), left=0.0, right=0.0)
        s_interp = s_re + 1j * s_im
        lo = (f_fft > 0.0) & (f_fft < freqs[0])
        s_interp[lo] = S_50_curve[0] * (f_fft[lo] / freqs[0])
        s_interp[0] = 0.0
        # Smooth rolloff above 1.5 GHz (outside openEMS f_max)
        hi = f_fft > freqs[-1]
        s_interp[hi] = S_50_curve[-1] * np.exp(-((f_fft[hi] - freqs[-1]) / 300e6)**2)

        # Gaussian-filtered CMOS step edge (10-90% rise time = t_rise_s)
        # Spectrum of edge derivative dV/dt = V_swing * exp(-(w*sigma)^2 / 2) where t_10_90 = 2.563 * sigma
        w = 2.0 * np.pi * f_fft
        sigma_t = t_rise_s / 2.563
        # Periodic bipolar square pulse at T = 512 ns (step up at t=60ns, step down at t=316ns)
        # Discrete DFT scaling: X_dft[k] = X_ctft(f_k) / dt so irfft(X_dft) has exact V_swing amplitude in Volts!
        V_agg_f = np.zeros_like(f_fft, dtype=np.complex128)
        nz = f_fft > 0
        V_agg_f[nz] = (1.0 / dt) * (V_swing / (1j * w[nz])) * np.exp(-0.5 * (w[nz] * sigma_t)**2) * (
            np.exp(-1j * w[nz] * 60e-9) - np.exp(-1j * w[nz] * 316e-9)
        )
        # Self-verify exact Volt amplitude of aggressor step waveform!
        v_check = np.fft.irfft(V_agg_f, n=Nfft)
        v_pp_check = float(np.max(v_check) - np.min(v_check))
        assert abs(v_pp_check - V_swing) / max(V_swing, 1e-9) < 0.03, f"FFT scaling error: {v_pp_check} vs {V_swing}"

        # Victim pin loading transfer factor from 50 Ohm openEMS reference to real Rev-B2 pin impedance
        Z_load = np.full_like(f_fft, 1e6 + 0j, dtype=np.complex128)
        if victim_is_cap_shunted:
            # FSR pin: C_pin=4pF || (j*w*L_tr + 0.05R + 1/(j*w*88nF))
            Z_cap_branch = 1j * w[nz] * (l_tr_nH * 1e-9) + 0.05 + 1.0 / (1j * w[nz] * C_FILT_EFF)
            Z_pin = 1.0 / (1j * w[nz] * (c_pin_pF * 1e-12))
            Z_load[nz] = 1.0 / (1.0 / Z_cap_branch + 1.0 / Z_pin)
            H_load = 2.0 * Z_load / (Z_load + 50.0)
        else:
            # High-Z analog mic node (PB2 = 10 kOhm || 4 pF, or MK1.1 = 300 Ohm || 4 pF)
            Z_in = 1.0 / (1.0 / 10e3 + 1j * w[nz] * (c_pin_pF * 1e-12))
            Z_load[nz] = Z_in
            H_load = 2.0 * Z_load / (Z_load + 50.0)
        H_load[0] = 0.0

        # Coupled transient waveform at victim pin
        V_50_t = np.fft.irfft(s_interp * V_agg_f, n=Nfft)
        V_pin_t = np.fft.irfft(s_interp * H_load * V_agg_f, n=Nfft)
        pk_50_mV = float(np.max(np.abs(V_50_t)) * 1e3)
        pk_pin_mV = float(np.max(np.abs(V_pin_t)) * 1e3)
        # Equivalent pulse RMS over one active clock period (e.g., 100 ns for 10 MHz SPI, 166.7 ns for 12 Mbps USB)
        rms_pin_mV = float(np.sqrt(np.mean(V_pin_t**2)) * 1e3)
        return dict(pk_50_mV=pk_50_mV, pk_pin_mV=pk_pin_mV, rms_pin_mV=rms_pin_mV)

    # Port indices in revb2_pcb_12port.s12p (0-based):
    # 0=USB_DP_U1, 1=USB_DM_U1, 4=SPI1_SCK, 5=SPI1_MOSI, 6=F1, 7=F2, 8=F3, 9=F4, 10=MIC_RAW, 11=MIC_IN
    victims = [
        ("F1_IN",   6, True),
        ("F2_IN",   7, True),
        ("F3_IN",   8, True),
        ("F4_IN",   9, True),
        ("MIC_RAW", 10, False),
        ("MIC_IN",  11, False),
    ]
    res = {}
    for vname, vidx, is_fsr in victims:
        # Differential USB: S_diff = (S_{v,0} - S_{v,1})/sqrt(2), V_diff = 3.3V -> single-ended drive +/-1.65V -> factor sqrt(2)
        # Exact: V_v = S_{v,0}*(+V_dp) + S_{v,1}*(-V_dm) = (S_{v,0} - S_{v,1}) * 1.65 V (plus 10% skew CM term!)
        s_usb_diff = (S[:, vidx, 0] - S[:, vidx, 1]) * 0.5   # * 3.3V differential swing
        s_usb_cm = (S[:, vidx, 0] + S[:, vidx, 1]) * 0.5     # * 0.33V (10% skew CM glitch)
        s_spi_sck = S[:, vidx, 4]
        s_spi_mosi = S[:, vidx, 5]

        usb_d = convolve_edge(s_usb_diff, 3.3, 4.0e-9, victim_is_cap_shunted=is_fsr)
        usb_c = convolve_edge(s_usb_cm,   0.33, 4.0e-9, victim_is_cap_shunted=is_fsr)
        spi_sck_med  = convolve_edge(s_spi_sck,  3.3, 8.0e-9, victim_is_cap_shunted=is_fsr)
        spi_sck_vh   = convolve_edge(s_spi_sck,  3.3, 2.0e-9, victim_is_cap_shunted=is_fsr)
        spi_mosi_med = convolve_edge(s_spi_mosi, 3.3, 8.0e-9, victim_is_cap_shunted=is_fsr)
        spi_mosi_vh  = convolve_edge(s_spi_mosi, 3.3, 2.0e-9, victim_is_cap_shunted=is_fsr)

        res[vname] = dict(
            usb_pk_mV=math.hypot(usb_d["pk_pin_mV"], usb_c["pk_pin_mV"]),
            usb_rms_mV=math.hypot(usb_d["rms_pin_mV"], usb_c["rms_pin_mV"]),
            spi_sck_med_pk_mV=spi_sck_med["pk_pin_mV"],
            spi_sck_vh_pk_mV=spi_sck_vh["pk_pin_mV"],
            spi_mosi_med_pk_mV=spi_mosi_med["pk_pin_mV"],
            spi_mosi_vh_pk_mV=spi_mosi_vh["pk_pin_mV"],
            spi_comb_med_pk_mV=spi_sck_med["pk_pin_mV"] + spi_mosi_med["pk_pin_mV"],
            spi_comb_vh_pk_mV=spi_sck_vh["pk_pin_mV"] + spi_mosi_vh["pk_pin_mV"],
        )

    # Also compute worst-case inter-FSR crosstalk when pressing finger F1 (0 -> 3.0 V in 1 ms tactile press,
    # or even an extreme 10 us mechanical shock impact!)
    fsr_bleed_uV = {}
    for i, ni in enumerate(["F1_IN", "F2_IN", "F3_IN", "F4_IN"]):
        for j, nj in enumerate(["F1_IN", "F2_IN", "F3_IN", "F4_IN"]):
            if j <= i:
                continue
            # Low-frequency mutual coupling at 100 MHz scaled down to 1 kHz tactile bandwidth (10^-5!)
            idx100 = int(np.argmin(np.abs(freqs - 100e6)))
            s100 = abs(S[idx100, 6 + i, 6 + j])
            # Even for a 10 us fast impact step (f_bw ~ 35 kHz): V_bleed = s100 * (35e3 / 100e6) * 3.0 V
            v_shock_uV = s100 * (35e3 / 100e6) * 3.0 * 1e6
            fsr_bleed_uV[f"{ni}_{nj}"] = float(v_shock_uV)

    return res, fsr_bleed_uV


def run_fsr_ngspice_sweep(pcb_emi, harness_data, r_pd_ohm=22_000.0, write_master_cir=True):
    """Run exact ngspice-47 transient co-simulation of Rev-B2 FSR400B front-end across full force sweep!

    Drives the exact circuit simultaneously with:
      - XC6206P332MR 3.3 V LDO (0.15 Ohm + realistic 1 kHz & 150 kHz VBUS ripple + 13.7 uF C2/C3/C13)
      - SCS0009 Servo Harness EMI (20 kHz 6V/0.5A PWM tr=100ns + 1 Mbps 5V UART tr=25ns + 8 MHz 1.8Vpp/0.25A brush arc)
        coupled via ACTUAL 3D openEMS M_eff & Cm_diff:
          * Untwisted 12 cm parallel pair  (openEMS Model 2: M=2.887 nH, Cm=0.024 pF)
          * Twisted ~15 tw/m (16.7 tw/m)   (openEMS Model 2: M=0.086 nH)
          * Twisted 1 turn/cm (100 tw/m)   (openEMS Model 2: M=0.017 nH)
          * Worst-case loose 28 cm untwisted loop (PEEC upper bound: M=49.54 nH, Cm=2.41 pF, NO cap & WITH 100 nF)
      - On-board openEMS PCB EMI (worst FSR channel: max across F1..F4 of USB 12 Mbps + SPI1 10 MHz)
        for BOTH Rev-B2 mandatory `SPI1 GPIO_SPEED_MEDIUM (8 ns)` AND worst-case `VERY_HIGH (2 ns)`!
    """
    c_untw = harness_data["cases"]["untwisted"]
    c_tw17 = harness_data["cases"]["twisted_17tpm"]
    c_tw100 = harness_data["cases"]["twisted_100tpm"]
    c_twpig = harness_data["cases"]["twisted_100tpm_pig"]

    M_untw = c_untw["M_eff_nH"]
    Cm_untw = max(c_untw["Cm_diff_pF"], 0.005)
    M_tw17 = c_tw17["M_eff_nH"]
    Cm_tw17 = max(c_tw17["Cm_diff_pF"], 0.0005)
    M_tw100 = c_tw100["M_eff_nH"]
    Cm_tw100 = max(c_tw100["Cm_diff_pF"], 0.0002)
    M_twpig = c_twpig["M_eff_nH"]
    Cm_twpig = max(c_twpig["Cm_diff_pF"], 0.002)

    # Worst-case openEMS PCB coupling across all 4 FSR channels (F1..F4)
    usb_fsr_pk_mV = max(pcb_emi[k]["usb_pk_mV"] for k in ("F1_IN", "F2_IN", "F3_IN", "F4_IN"))
    spi_med_pk_mV = max(pcb_emi[k]["spi_comb_med_pk_mV"] for k in ("F1_IN", "F2_IN", "F3_IN", "F4_IN"))
    spi_vh_pk_mV  = max(pcb_emi[k]["spi_comb_vh_pk_mV"]  for k in ("F1_IN", "F2_IN", "F3_IN", "F4_IN"))

    # Upper-bound loose 28 cm untwisted loop (from overnight PEEC F4 Ring 280 mm D=5 mm) for comparison
    M_loose_untw = 49.54
    Cm_loose_untw = 2.41

    def eval_one_point(pt_args):
        pt_idx, (f_g, f_N, r_fsr, regime) = pt_args
        v_dc_ideal = VDD * r_pd_ohm / (r_pd_ohm + r_fsr + R_LIM)
        z_th_ohm = 1.0 / (1.0 / r_pd_ohm + 1.0 / (r_fsr + R_LIM))
        is_master = (write_master_cir and f_g == 20.0 and r_pd_ohm == 22_000.0)
        cir_path = SIM_DIR / ("revb2_fsr_weak_signal.cir" if is_master else f"tmp_fsr_{int(r_pd_ohm)}_{pt_idx}.cir")

        # 55 us transient at 2 ns max step resolves 20 kHz PWM (50 us period), 1 Mbps UART (1 us bit),
        # 8 MHz commutator brush arc (125 ns period), 12 Mbps USB & 10 MHz SPI1 edges simultaneously!
        netlist = f"""* Rev-B2 FSR400B Weak-Signal + openEMS PCB/Harness EMI ngspice-47 Co-Simulation
* Operating point: Force = {f_g:.1f} g ({f_N:.2f} N), R_FSR = {r_fsr:.1f} Ohm, R_pd = {r_pd_ohm:.0f} Ohm
* openEMS Model 2 Harness (12cm, D=5mm): Untw M={M_untw:.3f}nH, Tw17 M={M_tw17:.3f}nH, Tw100 M={M_tw100:.3f}nH, TwPig M={M_twpig:.3f}nH
* openEMS Model 1 PCB (worst F1..F4): USB={usb_fsr_pk_mV:.3f} mV, SPI1_MED={spi_med_pk_mV:.3f} mV, SPI1_VH={spi_vh_pk_mV:.3f} mV

* 1) +3.3V XC6206P332MR LDO rail with realistic VBUS ripple + C2/C3/C13 (13.7 uF eff)
V33_DC v33_0 0 DC 3.30
V33_R1 v33_0 v33_1 SIN(0 0.16m 1k)
V33_R2 v33_1 v33_src SIN(0 0.90m 150k)
R_LDO  v33_src v33 0.15
R_C23  v33 c23_n 0.015
C_23   c23_n 0 13.7u IC=3.30
I_MCU  v33 0 DC 35m

* 2) Adjacent SCS0009 Servo Aggressor: 20 kHz 6V/0.5A PWM + 1 Mbps 5V UART + 8 MHz Brush Arc
V_PWM  srv_pwm  0 PULSE(0 6.0 10u 100n 100n 24.9u 50u)
V_UART srv_uart 0 PULSE(0 5.0 15u 25n 25n 475n 1.0u)
V_ARC  srv_arc  0 SIN(0 0.90 8Meg 22u 1.25Meg)
E_SRV_V srv_v 0 VALUE={{v(srv_pwm) + 0.5*v(srv_uart) + v(srv_arc)}}
R_PWM_L srv_pwm srv_pi 12.0
V_IM1   srv_pi 0 DC 0
R_U_L   srv_uart srv_ui 100.0
V_IM2   srv_ui 0 DC 0
I_ARC   0 srv_ai SIN(0 0.25 8Meg 22u 1.25Meg)
V_IM3   srv_ai 0 DC 0
* Exact di/dt sense via L_AGG = 100 nH -> V(agg_i) = 100nH * dI_tot/dt
B_ITOT  0 agg_i I = i(V_IM1) + i(V_IM2) + i(V_IM3)
L_AGG   agg_i 0 100n
R_AGGD  agg_i 0 100k

* 3) openEMS Model 1 On-Board PCB EMI (bipolar zero-mean pulses at MCU ADC1 pin!)
V_USB_P up 0 PULSE(0 {usb_fsr_pk_mV:.4f}m 6.00u 4n 4n 4n 166.67n)
V_USB_N un 0 PULSE(0 -{usb_fsr_pk_mV:.4f}m 6.0833u 4n 4n 4n 166.67n)
V_SPM_P spm 0 PULSE(0 {spi_med_pk_mV:.4f}m 6.02u 8n 8n 8n 100n)
V_SPM_N snm 0 PULSE(0 -{spi_med_pk_mV:.4f}m 6.07u 8n 8n 8n 100n)
V_SPV_P spv 0 PULSE(0 {spi_vh_pk_mV:.4f}m 6.02u 2n 2n 3n 100n)
V_SPV_N snv 0 PULSE(0 -{spi_vh_pk_mV:.4f}m 6.07u 2n 2n 3n 100n)

* --- Case 0: Quiet ratiometric baseline (identical 88nF cap, zero EMI) ---
R_LIM0 v33 n0_v33 {R_LIM}
R_FSR0 n0_v33 n0_in {r_fsr}
R_PD0  n0_in 0 {r_pd_ohm}
C_F0   n0_in 0 {C_FILT_EFF} IC={v_dc_ideal:.6f}

* --- Case 1: Untwisted 12cm (openEMS) + Rev-B2 100nF + openEMS PCB (USB + SPI1 MEDIUM) ---
R_LIM1 v33 n1_v33 {R_LIM}
E_IND1 n1_v33 n1_i VALUE={{({M_untw:.5f}/100.0)*v(agg_i)}}
R_FSR1 n1_i n1_c {r_fsr}
C_M1   srv_v n1_c {Cm_untw:.4f}p
R_PD1  n1_c 0 {r_pd_ohm}
L_C1   n1_c n1_e 0.8n
R_C1   n1_e n1_k 0.05
C_F1   n1_k 0 {C_FILT_EFF} IC={v_dc_ideal:.6f}
L_T1   n1_c n1_a 13n
B_P1   n1_a n1_pin V = v(up) + v(un) + v(spm) + v(snm)
C_P1   n1_pin 0 4p IC={v_dc_ideal:.6f}

* --- Case 2: Twisted ~15 tw/m (16.7 tw/m openEMS) + Rev-B2 100nF + openEMS PCB (MEDIUM) ---
R_LIM2 v33 n2_v33 {R_LIM}
E_IND2 n2_v33 n2_i VALUE={{({M_tw17:.5f}/100.0)*v(agg_i)}}
R_FSR2 n2_i n2_c {r_fsr}
C_M2   srv_v n2_c {Cm_tw17:.4f}p
R_PD2  n2_c 0 {r_pd_ohm}
L_C2   n2_c n2_e 0.8n
R_C2   n2_e n2_k 0.05
C_F2   n2_k 0 {C_FILT_EFF} IC={v_dc_ideal:.6f}
L_T2   n2_c n2_a 13n
B_P2   n2_a n2_pin V = v(up) + v(un) + v(spm) + v(snm)
C_P2   n2_pin 0 4p IC={v_dc_ideal:.6f}

* --- Case 3: Twisted 1 turn/cm (100 tw/m openEMS, Rev-B2 Production) + 100nF + PCB (MEDIUM) ---
R_LIM3 v33 n3_v33 {R_LIM}
E_IND3 n3_v33 n3_i VALUE={{({M_tw100:.5f}/100.0)*v(agg_i)}}
R_FSR3 n3_i n3_c {r_fsr}
C_M3   srv_v n3_c {Cm_tw100:.4f}p
R_PD3  n3_c 0 {r_pd_ohm}
L_C3   n3_c n3_e 0.8n
R_C3   n3_e n3_k 0.05
C_F3   n3_k 0 {C_FILT_EFF} IC={v_dc_ideal:.6f}
L_T3   n3_c n3_a 13n
B_P3   n3_a n3_pin V = v(up) + v(un) + v(spm) + v(snm)
C_P3   n3_pin 0 4p IC={v_dc_ideal:.6f}

* --- Case 4: Twisted 100 tw/m + 100nF + Worst-Case SPI1 VERY_HIGH (2ns) PCB ---
R_LIM4 v33 n4_v33 {R_LIM}
E_IND4 n4_v33 n4_i VALUE={{({M_tw100:.5f}/100.0)*v(agg_i)}}
R_FSR4 n4_i n4_c {r_fsr}
C_M4   srv_v n4_c {Cm_tw100:.4f}p
R_PD4  n4_c 0 {r_pd_ohm}
L_C4   n4_c n4_e 0.8n
R_C4   n4_e n4_k 0.05
C_F4   n4_k 0 {C_FILT_EFF} IC={v_dc_ideal:.6f}
L_T4   n4_c n4_a 13n
B_P4   n4_a n4_pin V = v(up) + v(un) + v(spv) + v(snv)
C_P4   n4_pin 0 4p IC={v_dc_ideal:.6f}

* --- Case 5: Loose 28cm Untwisted Loop + 100nF + PCB (MEDIUM) (Upper-Bound Harness Stress) ---
R_LIM5 v33 n5_v33 {R_LIM}
E_IND5 n5_v33 n5_i VALUE={{({M_loose_untw:.5f}/100.0)*v(agg_i)}}
R_FSR5 n5_i n5_c {r_fsr}
C_M5   srv_v n5_c {Cm_loose_untw:.4f}p
R_PD5  n5_c 0 {r_pd_ohm}
L_C5   n5_c n5_e 0.8n
R_C5   n5_e n5_k 0.05
C_F5   n5_k 0 {C_FILT_EFF} IC={v_dc_ideal:.6f}
L_T5   n5_c n5_a 13n
B_P5   n5_a n5_pin V = v(up) + v(un) + v(spm) + v(snm)
C_P5   n5_pin 0 4p IC={v_dc_ideal:.6f}

* --- Case 6: Untwisted 12cm NO 100nF Cap (why C5-C8 are mandatory!) ---
R_LIM6 v33 n6_v33 {R_LIM}
E_IND6 n6_v33 n6_i VALUE={{({M_untw:.5f}/100.0)*v(agg_i)}}
R_FSR6 n6_i n6_pin {r_fsr}
C_M6   srv_v n6_pin {Cm_untw:.4f}p
R_PD6  n6_pin 0 {r_pd_ohm}
C_P6   n6_pin 0 15p IC={v_dc_ideal:.6f}

.options method=gear maxord=2 reltol=1e-4
.tran 4n 60u 8u 4n uic
.control
run
let dv1 = v(n1_pin) - v(n0_in)
let dv2 = v(n2_pin) - v(n0_in)
let dv3 = v(n3_pin) - v(n0_in)
let dv4 = v(n4_pin) - v(n0_in)
let dv5 = v(n5_pin) - v(n0_in)
let dv6 = v(n6_pin) - v(n0_in)
let dl1 = 4095 * dv1 / v(v33)
let dl2 = 4095 * dv2 / v(v33)
let dl3 = 4095 * dv3 / v(v33)
let dl4 = 4095 * dv4 / v(v33)
let dl5 = 4095 * dv5 / v(v33)
let dl6 = 4095 * dv6 / v(v33)
let c0  = 4095 * v(n0_in) / v(v33)
meas tran v0_avg avg v(n0_in) from=8u to=60u
meas tran c0_avg avg c0 from=8u to=60u
meas tran rms1 rms dv1 from=8u to=60u
meas tran pp1  pp  dv1 from=8u to=60u
meas tran lsb1 rms dl1 from=8u to=60u
meas tran rms2 rms dv2 from=8u to=60u
meas tran pp2  pp  dv2 from=8u to=60u
meas tran lsb2 rms dl2 from=8u to=60u
meas tran rms3 rms dv3 from=8u to=60u
meas tran pp3  pp  dv3 from=8u to=60u
meas tran lsb3 rms dl3 from=8u to=60u
meas tran rms4 rms dv4 from=8u to=60u
meas tran pp4  pp  dv4 from=8u to=60u
meas tran lsb4 rms dl4 from=8u to=60u
meas tran rms5 rms dv5 from=8u to=60u
meas tran pp5  pp  dv5 from=8u to=60u
meas tran lsb5 rms dl5 from=8u to=60u
meas tran rms6 rms dv6 from=8u to=60u
meas tran pp6  pp  dv6 from=8u to=60u
meas tran lsb6 rms dl6 from=8u to=60u
echo "FSR_RES $&v0_avg $&c0_avg $&rms1 $&pp1 $&lsb1 $&rms2 $&pp2 $&lsb2 $&rms3 $&pp3 $&lsb3 $&rms4 $&pp4 $&lsb4 $&rms5 $&pp5 $&lsb5 $&rms6 $&pp6 $&lsb6"
quit
.endc
.end
"""
        with open(cir_path, "w") as f:
            f.write(netlist)
        stdout = run_ngspice(cir_path)
        if not is_master:
            cir_path.unlink(missing_ok=True)

        vals = None
        for line in stdout.splitlines():
            if line.strip().startswith("FSR_RES "):
                vals = [float(x) for x in line.strip().split()[1:]]
                break
        if vals is None or len(vals) != 20:
            raise RuntimeError(f"Failed to parse FSR_RES from ngspice output:\n{stdout[-1200:]}")

        v_out_mV = vals[0] * 1e3
        adc_counts = vals[1]
        v_th_uV = math.sqrt(K_B * T_K / C_FILT_EFF) * 1e6  # exact kT/C = 0.217 uV_rms!

        case_names = [
            "untw_12cm_100n",
            "tw17_12cm_100n",
            "tw100_12cm_100n",
            "tw100_spi_vh",
            "untw_28cm_loose_100n",
            "untw_12cm_nocap",
        ]
        case_metrics = {}
        for idx, cname in enumerate(case_names):
            emi_rms_uV = vals[2 + 3 * idx] * 1e6
            emi_pp_mV = vals[3 + 3 * idx] * 1e3
            emi_rms_lsb = vals[4 + 3 * idx]

            # Total noise budgets: Single-shot (1x), 4x HW OSR, 16x HW OSR (effective 14-bit)
            # Note: uncorrelated ADC + EMI noise averages down as 1/sqrt(OSR); quantization drops with OSR
            sig_1x_lsb = math.sqrt(SIGMA_QUANT_LSB**2 + SIGMA_ADC_INT_LSB**2 + emi_rms_lsb**2)
            sig_4x_lsb = math.sqrt((SIGMA_QUANT_LSB / 2.0)**2 + (SIGMA_ADC_INT_LSB / 2.0)**2 + (emi_rms_lsb / 2.0)**2)
            sig_16x_lsb = math.sqrt((SIGMA_QUANT_LSB / 4.0)**2 + (SIGMA_ADC_INT_LSB / 4.0)**2 + (emi_rms_lsb / 4.0)**2)
            case_metrics[cname] = dict(
                emi_rms_uV=emi_rms_uV,
                emi_pp_mV=emi_pp_mV,
                emi_rms_lsb=emi_rms_lsb,
                tot_1x_lsb=sig_1x_lsb,
                tot_4x_lsb=sig_4x_lsb,
                tot_16x_lsb=sig_16x_lsb,
                tot_1x_uV=sig_1x_lsb * LSB_UV,
                tot_4x_uV=sig_4x_lsb * LSB_UV,
                tot_16x_uV=sig_16x_lsb * LSB_UV,
            )

        return dict(
            force_g=f_g, force_N=f_N, regime=regime,
            r_fsr_ohm=r_fsr, z_th_kohm=z_th_ohm * 1e-3,
            v_out_mV=v_out_mV, adc_counts_12b=adc_counts,
            ktc_thermal_uV=v_th_uV,
            cases=case_metrics,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results_rows = list(pool.map(eval_one_point, enumerate(FORCE_SWEEP_POINTS)))

    # Compute SNR (dB) and sigma detection margin relative to 0 g idle baseline!
    v_idle_mV = results_rows[0]["v_out_mV"]
    c_idle = results_rows[0]["adc_counts_12b"]
    for row in results_rows:
        dv_sig_mV = max(row["v_out_mV"] - v_idle_mV, 0.0)
        dc_sig_lsb = max(row["adc_counts_12b"] - c_idle, 0.0)
        row["delta_v_mV"] = dv_sig_mV
        row["delta_lsb"] = dc_sig_lsb
        for cname, cm in row["cases"].items():
            for tag in ("1x", "4x", "16x"):
                sig_l = cm[f"tot_{tag}_lsb"]
                margin = dc_sig_lsb / max(sig_l, 1e-9)
                snr_db = 20.0 * math.log10(margin) if margin > 0 else -99.0
                cm[f"margin_sigma_{tag}"] = margin
                cm[f"snr_db_{tag}"] = snr_db

    # Compute exact minimum reliably detectable force (5-sigma threshold = 14.0 dB SNR)
    # for BOTH bare FSR400B AND mild 20 g TPU-dome preloaded FSR400B!
    def find_min_force(sigma_lsb, preloaded=False):
        v0_ref = VDD * r_pd_ohm / (r_pd_ohm + (r_fsr_preloaded(0.0) if preloaded else 10e6) + R_LIM)
        c0_ref = ADC_FS * v0_ref / VDD
        target_dc = 5.0 * sigma_lsb
        f_grid = np.geomspace(0.05, 200.0, 2000)
        for fg in f_grid:
            rf_val = r_fsr_preloaded(fg) if preloaded else r_fsr_bare(fg)
            vc = VDD * r_pd_ohm / (r_pd_ohm + rf_val + R_LIM)
            dc = ADC_FS * vc / VDD - c0_ref
            if dc >= target_dc:
                return float(fg)
        return float("inf")

    # Use idle (0g) & light-contact (2g) max noise floor for conservative 5-sigma detection limit
    min_detect = {}
    for cname in ("untw_12cm_100n", "tw17_12cm_100n", "tw100_12cm_100n", "tw100_spi_vh", "untw_28cm_loose_100n", "untw_12cm_nocap"):
        min_detect[cname] = {}
        for tag in ("1x", "4x", "16x"):
            sig_floor = max(results_rows[0]["cases"][cname][f"tot_{tag}_lsb"],
                            results_rows[1]["cases"][cname][f"tot_{tag}_lsb"])
            fg_bare = find_min_force(sig_floor, preloaded=False)
            fg_pre = find_min_force(sig_floor, preloaded=True)
            min_detect[cname][tag] = dict(
                noise_floor_lsb=sig_floor,
                min_force_bare_g=fg_bare, min_force_bare_mN=fg_bare * 9.80665,
                min_force_preloaded_g=fg_pre, min_force_preloaded_mN=fg_pre * 9.80665,
            )

    # Also compute mild 20 g TPU preload incremental table for 2 g, 5 g, 10 g, 20 g, 50 g
    preload_rows = []
    v_pre0 = VDD * r_pd_ohm / (r_pd_ohm + r_fsr_preloaded(0.0) + R_LIM)
    c_pre0 = ADC_FS * v_pre0 / VDD
    sig_prod_1x = results_rows[4]["cases"]["tw100_12cm_100n"]["tot_1x_lsb"]
    sig_prod_4x = results_rows[4]["cases"]["tw100_12cm_100n"]["tot_4x_lsb"]
    sig_prod_16x = results_rows[4]["cases"]["tw100_12cm_100n"]["tot_16x_lsb"]
    for df_g in (0.0, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0):
        rf_p = r_fsr_preloaded(df_g)
        vp = VDD * r_pd_ohm / (r_pd_ohm + rf_p + R_LIM)
        cp = ADC_FS * vp / VDD
        dv_mV = (vp - v_pre0) * 1e3
        dc = cp - c_pre0
        preload_rows.append(dict(
            delta_force_g=df_g, delta_force_mN=df_g * 9.80665,
            r_fsr_ohm=rf_p, delta_v_mV=dv_mV, delta_lsb=dc,
            snr_1x_db=20.0 * math.log10(dc / sig_prod_1x) if dc > 0 else -99.0,
            snr_4x_db=20.0 * math.log10(dc / sig_prod_4x) if dc > 0 else -99.0,
            snr_16x_db=20.0 * math.log10(dc / sig_prod_16x) if dc > 0 else -99.0,
            margin_4x_sigma=dc / sig_prod_4x,
        ))

    return dict(
        r_pd_ohm=r_pd_ohm,
        pcb_emi_used_mV=dict(usb_fsr_pk_mV=usb_fsr_pk_mV, spi_med_pk_mV=spi_med_pk_mV, spi_vh_pk_mV=spi_vh_pk_mV),
        force_sweep=results_rows,
        min_detectable_force_5sigma=min_detect,
        tpu_20g_preload_sweep=preload_rows,
    )


def run_pulldown_trade_study(pcb_emi, harness_data):
    """Compare hand-swappable 0603 R7-R10 pull-down resistors: 10k vs 22k (default) vs 47k vs 100k."""
    print("\n======== R7-R10 PULL-DOWN RESISTOR TRADE STUDY (10k / 22k / 47k / 100k) ========")
    trade = []
    for r_pd in (10_000.0, 22_000.0, 47_000.0, 100_000.0):
        sw = run_fsr_ngspice_sweep(pcb_emi, harness_data, r_pd_ohm=r_pd, write_master_cir=(r_pd == 22_000.0))
        rows = {r["force_g"]: r for r in sw["force_sweep"]}
        # Dynamic span over raspberry grasp range (20 g -> 500 g -> 1000 g)
        r_500 = 4200.0
        v_2g = rows[2.0]["v_out_mV"]
        v_20g = rows[20.0]["v_out_mV"]
        v_50g = rows[50.0]["v_out_mV"]
        v_200g = rows[200.0]["v_out_mV"]
        v_500g = 1e3 * VDD * r_pd / (r_pd + r_500 + R_LIM)
        v_1000g = rows[1000.0]["v_out_mV"]
        span_20_500_pct = 100.0 * (v_500g - v_20g) / (VDD * 1e3)
        headroom_200_1000_pct = 100.0 * (v_1000g - v_200g) / (VDD * 1e3)
        # Max RC time constant (open / light touch) tau = R_pd * C_filt_eff -> f_c & t_90% = 2.303*tau
        tau_ms = r_pd * C_FILT_EFF * 1e3
        fc_hz = 1.0 / (2.0 * math.pi * r_pd * C_FILT_EFF)
        t90_ms = 2.3026 * tau_ms
        # Exact ADC1 charge-pump DC crosstalk @ 200 Hz & 1 kHz: delta_V = C_ADC * 3.2V * f_scan * R_pd
        # (from STM32G431 C_ADC = 5 pF switching from 3.2V hard-pressed adjacent finger to 0V open finger)
        cp_200hz_lsb = (5e-12 * 3.2 * 200.0 * r_pd) / LSB_V
        cp_1khz_lsb = (5e-12 * 3.2 * 1000.0 * r_pd) / LSB_V
        # 220 Ohm limiter full-scale shift: 220 / (R_pd + 220)
        lim_err_pct = 100.0 * R_LIM / (r_pd + R_LIM)
        snr_2g_4x = rows[2.0]["cases"]["tw100_12cm_100n"]["snr_db_4x"]
        snr_20g_4x = rows[20.0]["cases"]["tw100_12cm_100n"]["snr_db_4x"]
        min_f_bare = sw["min_detectable_force_5sigma"]["tw100_12cm_100n"]["4x"]["min_force_bare_g"]
        min_f_pre = sw["min_detectable_force_5sigma"]["tw100_12cm_100n"]["4x"]["min_force_preloaded_g"]

        rec = dict(
            r_pd_kohm=r_pd * 1e-3,
            v_2g_mV=v_2g, v_20g_mV=v_20g, v_50g_mV=v_50g, v_200g_mV=v_200g, v_500g_mV=v_500g, v_1000g_mV=v_1000g,
            span_20_500_pct=span_20_500_pct, headroom_200_1000_pct=headroom_200_1000_pct,
            rc_tau_ms=tau_ms, rc_fc_hz=fc_hz, rc_t90_ms=t90_ms,
            charge_pump_200hz_lsb=cp_200hz_lsb, charge_pump_1khz_lsb=cp_1khz_lsb,
            limiter_220r_err_pct=lim_err_pct,
            snr_2g_4x_db=snr_2g_4x, snr_20g_4x_db=snr_20g_4x,
            min_force_bare_4x_g=min_f_bare, min_force_preloaded_4x_g=min_f_pre,
            full_sweep=(sw if r_pd == 22_000.0 else None),
        )
        trade.append(rec)
        print(f"  R_pd={r_pd*1e-3:5.0f}k | V(2g/20g/50g/200g)={v_2g:5.1f}/{v_20g:5.1f}/{v_50g:6.1f}/{v_200g:6.1f} mV | "
              f"20-500g span={span_20_500_pct:4.1f}% | t90={t90_ms:4.1f}ms ({fc_hz:5.1f}Hz) | "
              f"CP@1kHz={cp_1khz_lsb:4.2f} LSB | 220R err={lim_err_pct:4.2f}% | SNR(2g,4x)={snr_2g_4x:4.1f} dB")
    return trade


def run_adc_sh_settling_ngspice():
    """Verify exact STM32G431 ADC1 sample-and-hold (C_ADC = 5 pF, R_AIN = 1.2 kOhm) kickback
    and settling across R_pd = 10k / 22k / 47k / 100k with C5-C8 = 88 nF eff (and without cap!).
    Worst-case adjacent channel switch: C_ADC pre-charged to 3.20 V switching onto a 0.024 V (2 g) finger!
    """
    print("\n======== STM32G431 ADC1 S&H SETTLING VERIFICATION (C_ADC=5 pF, R_AIN=1.2 kOhm) ========")
    cir_path = SIM_DIR / "tmp_adc_sh.cir"
    # Test worst-case 2 g channel (V_node = 24.0 mV) with C_ADC pre-charged to 3.20 V,
    # sampling switch closes at t=100ns for t_samp = 5.82 us (247.5 cyc @ 42.5 MHz) & 15.07 us (640.5 cyc)
    netlist = f"""* STM32G431 ADC1 S&H Kickback & Settling Verification (C_ADC=5 pF, R_AIN=1.2 kOhm)
.model SW_SH sw(vt=1.5 vh=0.1 ron=1200 roff=1G)
V_CLK clk 0 PULSE(0 3.3 100n 5n 5n 16u 30u)
V33   v33 0 DC 3.30

* Case A: Rev-B2 22k || 88nF (2g light touch, R_FSR=3M, V_eq=24.02mV)
R_FA  v33 n_a 3.00022Meg
R_PDA n_a 0 22k
C_FA  n_a 0 88n IC=0.024022
C_PA  n_a 0 4p  IC=0.024022
S_A   n_a sh_a clk 0 SW_SH
C_A   sh_a 0 5p IC=3.20

* Case B: 100k || 88nF (2g light touch, R_FSR=3M, V_eq=106.45mV)
R_FB  v33 n_b 3.00022Meg
R_PDB n_b 0 100k
C_FB  n_b 0 88n IC=0.106444
C_PB  n_b 0 4p  IC=0.106444
S_B   n_b sh_b clk 0 SW_SH
C_B   sh_b 0 5p IC=3.20

* Case C: NO 100nF Cap (22k, 2g light touch, only 4pF pin cap!)
R_FC  v33 n_c 3.00022Meg
R_PDC n_c 0 22k
C_PC  n_c 0 4p  IC=0.024022
S_C   n_c sh_c clk 0 SW_SH
C_C   sh_c 0 5p IC=3.20

.options method=gear maxord=2 reltol=1e-5
.tran 10n 16u 0 20n uic
.control
run
meas tran va_5u  find v(sh_a) at=5.92u
meas tran va_15u find v(sh_a) at=15.17u
meas tran vb_5u  find v(sh_b) at=5.92u
meas tran vc_5u  find v(sh_c) at=5.92u
meas tran vc_15u find v(sh_c) at=15.17u
echo "SH_RES $&va_5u $&va_15u $&vb_5u $&vc_5u $&vc_15u"
quit
.endc
.end
"""
    with open(cir_path, "w") as f:
        f.write(netlist)
    stdout = run_ngspice(cir_path)
    cir_path.unlink(missing_ok=True)
    vals = None
    for line in stdout.splitlines():
        if line.strip().startswith("SH_RES "):
            vals = [float(x) for x in line.strip().split()[1:]]
            break
    if vals is None or len(vals) != 5:
        raise RuntimeError(f"Failed to parse SH_RES:\n{stdout[-1000:]}")
    err_22k_5u_lsb  = (vals[0] - 0.024022) / LSB_V
    err_22k_15u_lsb = (vals[1] - 0.024022) / LSB_V
    err_100k_5u_lsb = (vals[2] - 0.106444) / LSB_V
    err_nocap_5u_lsb  = (vals[3] - 0.024022) / LSB_V
    err_nocap_15u_lsb = (vals[4] - 0.024022) / LSB_V
    print(f"  Rev-B2 22k || 88nF:  err @ 247.5 cyc (5.8us) = {err_22k_5u_lsb:+.4f} LSB ({err_22k_5u_lsb*LSB_UV:+.1f} uV) | "
          f"@ 640.5 cyc (15.1us) = {err_22k_15u_lsb:+.4f} LSB")
    print(f"  100k   || 88nF:      err @ 247.5 cyc (5.8us) = {err_100k_5u_lsb:+.4f} LSB ({err_100k_5u_lsb*LSB_UV:+.1f} uV)")
    print(f"  NO cap (22k, 4pF):   err @ 247.5 cyc (5.8us) = {err_nocap_5u_lsb:+.3f} LSB | @ 640.5 cyc = {err_nocap_15u_lsb:+.3f} LSB")
    return dict(
        c_adc_pF=5.0, r_ain_ohm=1200.0, v_prev_ch_V=3.20,
        err_22k_88n_247cyc_lsb=err_22k_5u_lsb,
        err_22k_88n_640cyc_lsb=err_22k_15u_lsb,
        err_100k_88n_247cyc_lsb=err_100k_5u_lsb,
        err_22k_nocap_247cyc_lsb=err_nocap_5u_lsb,
        err_22k_nocap_640cyc_lsb=err_nocap_15u_lsb,
    )


def run_mic_openems_ngspice(pcb_emi):
    """Verify genuinely weak ZTS6216 analog mic (1 mV & 10 mV AC) through Rev-B2 R23/C21 -> C19 -> OPAMP3 (-15x/-31x)
    driven by ACTUAL openEMS S_{MIC_RAW, USB/SPI} and S_{MIC_IN, USB/SPI}!
    """
    print("\n======== ZTS6216 WEAK-SIGNAL MIC VERIFICATION (openEMS S_{MIC,USB/SPI} + ngspice-47 + FIR) ========")
    raw_usb = pcb_emi["MIC_RAW"]["usb_pk_mV"]
    raw_spi_med = pcb_emi["MIC_RAW"]["spi_comb_med_pk_mV"]
    raw_spi_vh = pcb_emi["MIC_RAW"]["spi_comb_vh_pk_mV"]
    in_usb = pcb_emi["MIC_IN"]["usb_pk_mV"]
    in_spi_med = pcb_emi["MIC_IN"]["spi_comb_med_pk_mV"]
    in_spi_vh = pcb_emi["MIC_IN"]["spi_comb_vh_pk_mV"]
    print(f"  openEMS PCB coupling -> MIC_RAW (pre-R23/C21): USB={raw_usb:.3f} mV, SPI1_MED={raw_spi_med:.3f} mV, SPI1_VH={raw_spi_vh:.3f} mV")
    print(f"  openEMS PCB coupling -> MIC_IN  (post-C19 PB2): USB={in_usb:.3f} mV, SPI1_MED={in_spi_med:.3f} mV, SPI1_VH={in_spi_vh:.3f} mV")

    cir_path = SIM_DIR / "revb2_mic_openems_emi.cir"
    out_txt = SIM_DIR / "tmp_mic_openems.txt"

    # Test 2.0 kHz weak acoustic tone: 1.0 mV_rms (1.414 mV_pk = ~72 dB SPL) AND 10 mV_rms (92 dB SPL)
    # under BOTH SPI1 MEDIUM (8 ns, Rev-B2 target) AND SPI1 VERY_HIGH (2 ns), at -15x and -31x!
    # Exact bipolar edge-coupled spikes on MIC_RAW and MIC_IN from Model 1 openEMS convolution.
    netlist = f"""* Rev-B2 ZTS6216 Analog Mic Chain Driven by Actual openEMS PCB S-Parameter EMI
* Path: MK1 (Zout=300R, 1 mV_rms @ 2kHz) -> R23 (1.0k) + C21 (10nF) -> C19 (0.85uF eff) -> OPAMP3 (-15x/-31x) -> ADC2

.subckt OPAMP3_G4 vp vm vout vdd gnd
R_IN vp vm 100Meg
G_OL gnd n_ol vp vm 10m
R_OL n_ol gnd 1Meg
C_OL n_ol gnd 212.2066p
E_BUF vout_i gnd n_ol gnd 1.0
R_OUT vout_i vout 150
.ends OPAMP3_G4

V33 v33 0 DC 3.30
VBIAS mic_bias 0 DC 1.65

* Weak 1.0 mV_rms (1.414 mV_pk, ~72 dB SPL) 2.0 kHz acoustic signal at MK1.1
V_SIG sig_1m 0 SIN(0.90 1.414m 2k)

* openEMS PCB EMI bipolar edge spikes on MIC_RAW (before R23/C21) & MIC_IN (after C19, at PB2):
*   USB 12 Mbps (4 ns edges every 83.33 ns) + SPI1 10 MHz (8 ns MEDIUM or 2 ns VERY_HIGH edges every 50 ns)
V_RAW_UP  raw_up  0 PULSE(0  {raw_usb:.4f}m 5.00u 4n 4n 4n 166.67n)
V_RAW_UN  raw_un  0 PULSE(0 -{raw_usb:.4f}m 5.0833u 4n 4n 4n 166.67n)
V_RAW_SMP raw_smp 0 PULSE(0  {raw_spi_med:.4f}m 10.00u 8n 8n 8n 100n)
V_RAW_SMN raw_smn 0 PULSE(0 -{raw_spi_med:.4f}m 10.05u 8n 8n 8n 100n)

V_IN_UP   in_up   0 PULSE(0  {in_usb:.4f}m 5.00u 4n 4n 4n 166.67n)
V_IN_UN   in_un   0 PULSE(0 -{in_usb:.4f}m 5.0833u 4n 4n 4n 166.67n)
V_IN_SMP  in_smp  0 PULSE(0  {in_spi_med:.4f}m 10.00u 8n 8n 8n 100n)
V_IN_SMN  in_smn  0 PULSE(0 -{in_spi_med:.4f}m 10.05u 8n 8n 8n 100n)
V_IN_SVP  in_svp  0 PULSE(0  {in_spi_vh:.4f}m 10.00u 2n 2n 3n 100n)
V_IN_SVN  in_svn  0 PULSE(0 -{in_spi_vh:.4f}m 10.05u 2n 2n 3n 100n)

* --- Branch A: Rev-B2 Production (-31x, R23/C21 + SPI1 MEDIUM 8ns) ---
B_MK_A mk_a 0 V = v(sig_1m) + v(raw_up) + v(raw_un) + v(raw_smp) + v(raw_smn)
R_ZA   mk_a raw_a 300
R23_A  raw_a lpf_a 1k
C21_A  lpf_a 0 10n IC=0.90
C19_A  lpf_a c19_a 0.85u IC=-0.75
B_INJ_A c19_a pb2_a V = v(in_up) + v(in_un) + v(in_smp) + v(in_smn)
R1_A   pb2_a vm_a 10k
R2_A   vm_a vout_31_med 310k
X_OPA  mic_bias vm_a vout_31_med v33 0 OPAMP3_G4
C_ADC_A vout_31_med 0 5p IC=1.65

* --- Branch B: Rev-B2 -15x (R23/C21 + SPI1 MEDIUM 8ns) ---
B_MK_B mk_b 0 V = v(sig_1m) + v(raw_up) + v(raw_un) + v(raw_smp) + v(raw_smn)
R_ZB   mk_b raw_b 300
R23_B  raw_b lpf_b 1k
C21_B  lpf_b 0 10n IC=0.90
C19_B  lpf_b c19_b 0.85u IC=-0.75
B_INJ_B c19_b pb2_b V = v(in_up) + v(in_un) + v(in_smp) + v(in_smn)
R1_B   pb2_b vm_b 10k
R2_B   vm_b vout_15_med 150k
X_OPB  mic_bias vm_b vout_15_med v33 0 OPAMP3_G4
C_ADC_B vout_15_med 0 5p IC=1.65

* --- Branch C: Worst-Case SPI1 VERY_HIGH (2ns) (-31x, R23/C21) ---
B_MK_C mk_c 0 V = v(sig_1m) + v(raw_up) + v(raw_un) + v(raw_smp) + v(raw_smn)
R_ZC   mk_c raw_c 300
R23_C  raw_c lpf_c 1k
C21_C  lpf_c 0 10n IC=0.90
C19_C  lpf_c c19_c 0.85u IC=-0.75
B_INJ_C c19_c pb2_c V = v(in_up) + v(in_un) + v(in_svp) + v(in_svn)
R1_C   pb2_c vm_c 10k
R2_C   vm_c vout_31_vh 310k
X_OPC  mic_bias vm_c vout_31_vh v33 0 OPAMP3_G4
C_ADC_C vout_31_vh 0 5p IC=1.65

* --- Branch D: Ideal Quiet Reference (-31x, zero EMI) ---
R_ZD   sig_1m raw_d 300
R23_D  raw_d lpf_d 1k
C21_D  lpf_d 0 10n IC=0.90
C19_D  lpf_d pb2_d 0.85u IC=-0.75
R1_D   pb2_d vm_d 10k
R2_D   vm_d vout_31_ref 310k
X_OPD  mic_bias vm_d vout_31_ref v33 0 OPAMP3_G4
C_ADC_D vout_31_ref 0 5p IC=1.65

* --- Branch E: Ideal Quiet Reference (-15x, zero EMI) ---
R_ZE   sig_1m raw_e 300
R23_E  raw_e lpf_e 1k
C21_E  lpf_e 0 10n IC=0.90
C19_E  lpf_e pb2_e 0.85u IC=-0.75
R1_E   pb2_e vm_e 10k
R2_E   vm_e vout_15_ref 150k
X_OPE  mic_bias vm_e vout_15_ref v33 0 OPAMP3_G4
C_ADC_E vout_15_ref 0 5p IC=1.65

.options method=gear maxord=2 reltol=1e-4
* TSTEP = 39.0625 ns (25.6 MHz = exact 100x multiple of 256 kSPS ADC2, > 2x 10 MHz SPI1 Nyquist!)
.tran 39.0625n 1.2m 0.2m 20n uic
.control
run
let e31_m = v(vout_31_med) - v(vout_31_ref)
let e31_v = v(vout_31_vh)  - v(vout_31_ref)
let e15_m = v(vout_15_med) - v(vout_15_ref)
meas tran e31_m_rms rms e31_m from=0.2m to=1.2m
meas tran e31_v_rms rms e31_v from=0.2m to=1.2m
meas tran e15_m_rms rms e15_m from=0.2m to=1.2m
echo "MIC_RAW_RMS $&e31_m_rms $&e31_v_rms $&e15_m_rms"
linearize v(vout_31_med) v(vout_15_med) v(vout_31_vh) v(vout_31_ref) v(vout_15_ref)
wrdata {out_txt.name} v(vout_31_med) v(vout_15_med) v(vout_31_vh) v(vout_31_ref) v(vout_15_ref)
quit
.endc
.end
"""
    with open(cir_path, "w") as f:
        f.write(netlist)
    stdout = run_ngspice(cir_path)
    arr = load_wrdata(out_txt, 10)
    out_txt.unlink(missing_ok=True)

    raw_vals = None
    for line in stdout.splitlines():
        if line.strip().startswith("MIC_RAW_RMS "):
            raw_vals = [float(x) for x in line.strip().split()[1:]]
            break
    if raw_vals is None or len(raw_vals) != 3:
        raise RuntimeError(f"Failed to parse MIC_RAW_RMS:\n{stdout[-1000:]}")

    t = arr[:, 0]
    v31_med = arr[:, 1]
    v15_med = arr[:, 3]
    v31_vh  = arr[:, 5]
    v31_ref = arr[:, 7]
    v15_ref = arr[:, 9]

    # Exact full-bandwidth raw EMI residual at OPAMP3 output (before 256 kSPS FIR)
    e31_med_raw_mV = raw_vals[0] * 1e3
    e31_vh_raw_mV  = raw_vals[1] * 1e3
    e15_med_raw_mV = raw_vals[2] * 1e3
    # Sample at exact 256 kSPS (Rev-B2 ADC2 circular DMA) and pass through 129-tap 12 kHz Blackman FIR!
    fs_adc2 = 256_000.0
    t_samp = np.arange(t[0] + 1e-6, t[-1] - 1e-6, 1.0 / fs_adc2)
    h_fir = signal.firwin(129, 12_000.0, fs=fs_adc2, window="blackman")

    def eval_mic_chain(v_sig, v_ref, gain_nom, v_in_mV_rms):
        y_s = np.interp(t_samp, t, v_sig)
        y_r = np.interp(t_samp, t, v_ref)
        err_256k = y_s - y_r
        err_fir = signal.lfilter(h_fir, 1.0, err_256k)[128:]
        emi_out_uV = float(np.sqrt(np.mean(err_fir**2)) * 1e6)
        # Include ZTS6216 intrinsic noise (7.07 uV_rms) + OPAMP3 noise (35 nV/rtHz * sqrt(12kHz) = 3.83 uV_rms) + ADC2 12-bit quant/8x-OSR
        mic_intr_in_uV = math.hypot(7.07, 3.83)  # 8.04 uV_rms input-referred
        adc2_in_uV = (LSB_UV * 0.506 / math.sqrt(8.0)) / gain_nom
        emi_in_uV = emi_out_uV / gain_nom
        tot_in_uV = math.sqrt(mic_intr_in_uV**2 + adc2_in_uV**2 + emi_in_uV**2)
        snr_db = 20.0 * math.log10((v_in_mV_rms * 1e3) / tot_in_uV)
        return dict(emi_post_fir_out_uV=emi_out_uV, emi_in_ref_uV=emi_in_uV, tot_in_ref_uV=tot_in_uV, snr_db=snr_db)

    m31_med_1m  = eval_mic_chain(v31_med, v31_ref, 27.43, 1.0)
    m31_med_10m = eval_mic_chain(v31_med, v31_ref, 27.43, 10.0)
    m31_vh_1m   = eval_mic_chain(v31_vh,  v31_ref, 27.43, 1.0)
    m15_med_1m  = eval_mic_chain(v15_med, v15_ref, 13.27, 1.0)
    m15_med_10m = eval_mic_chain(v15_med, v15_ref, 13.27, 10.0)

    print(f"  OPAMP3 (-31x) Raw Wideband EMI: SPI1_MED = {e31_med_raw_mV:.3f} mV_rms | SPI1_VH = {e31_vh_raw_mV:.3f} mV_rms")
    print(f"  OPAMP3 (-15x) Raw Wideband EMI: SPI1_MED = {e15_med_raw_mV:.3f} mV_rms")
    print(f"  Post-256kSPS FIR (-31x, MED):   EMI_in_ref = {m31_med_1m['emi_in_ref_uV']:.2f} uV_rms | "
          f"1 mV_rms SNR = {m31_med_1m['snr_db']:.1f} dB | 10 mV_rms SNR = {m31_med_10m['snr_db']:.1f} dB")
    print(f"  Post-256kSPS FIR (-15x, MED):   EMI_in_ref = {m15_med_1m['emi_in_ref_uV']:.2f} uV_rms | "
          f"1 mV_rms SNR = {m15_med_1m['snr_db']:.1f} dB | 10 mV_rms SNR = {m15_med_10m['snr_db']:.1f} dB")

    return dict(
        openems_pcb_coupling_mV=dict(
            mic_raw_usb=raw_usb, mic_raw_spi_med=raw_spi_med, mic_raw_spi_vh=raw_spi_vh,
            mic_in_usb=in_usb, mic_in_spi_med=in_spi_med, mic_in_spi_vh=in_spi_vh,
        ),
        opamp3_31x_raw_emi_med_mV_rms=e31_med_raw_mV,
        opamp3_31x_raw_emi_vh_mV_rms=e31_vh_raw_mV,
        opamp3_15x_raw_emi_med_mV_rms=e15_med_raw_mV,
        gain_31x_med_1mV=m31_med_1m,
        gain_31x_med_10mV=m31_med_10m,
        gain_31x_vh_1mV=m31_vh_1m,
        gain_15x_med_1mV=m15_med_1m,
        gain_15x_med_10mV=m15_med_10m,
    )


def main():
    print("======== MODEL 3: END-TO-END FSR400B WEAK-SIGNAL + ZTS6216 MIC + openEMS/ngspice-47 ========")
    with open(SIM_DIR / "openems_harness_results.json") as f:
        harness_data = json.load(f)

    pcb_emi, fsr_bleed_uV = extract_pcb_edge_transients_from_openems()
    print("\n--- openEMS Model 1 PCB Transient Coupling (convolved from revb2_pcb_12port.s12p) ---")
    for vn, d in pcb_emi.items():
        print(f"  {vn:8s}: USB={d['usb_pk_mV']:6.3f} mV pk | SPI1_MED(8ns)={d['spi_comb_med_pk_mV']:6.3f} mV pk | "
              f"SPI1_VH(2ns)={d['spi_comb_vh_pk_mV']:6.3f} mV pk")
    max_bleed_uV = max(fsr_bleed_uV.values())
    print(f"  Worst inter-FSR bleed (10 us shock step): {max_bleed_uV:.2f} uV ({max_bleed_uV/LSB_UV:.4f} LSB; "
          f"< {max_bleed_uV*0.01/LSB_UV:.5f} LSB for 1 ms tactile press!)")

    adc_sh = run_adc_sh_settling_ngspice()
    trade = run_pulldown_trade_study(pcb_emi, harness_data)
    default_22k = [t for t in trade if abs(t["r_pd_kohm"] - 22.0) < 0.1][0]["full_sweep"]

    print("\n--- Rev-B2 Production (R7-R10 = 22 kOhm, Twisted 1 t/cm, 100 nF, SPI1 MEDIUM) Weak-Signal Table ---")
    print(f"{'Force':>10s} | {'R_FSR':>9s} | {'V_out':>7s} | {'Z_th':>6s} | {'LSB':>6s} | {'EMI uV':>7s} | {'Tot 1x/4x/16x LSB':>17s} | {'SNR 1x/4x/16x dB':>18s} | {'Margin 4x':>9s}")
    for r in default_22k["force_sweep"]:
        cm = r["cases"]["tw100_12cm_100n"]
        print(f"{r['force_g']:6.0f}g/{r['force_N']:4.2f}N | {r['r_fsr_ohm']/1e3:7.1f}k | {r['v_out_mV']:6.1f}mV | "
              f"{r['z_th_kohm']:5.2f}k | {r['adc_counts_12b']:6.1f} | {cm['emi_rms_uV']:6.1f}u | "
              f"{cm['tot_1x_lsb']:4.2f}/{cm['tot_4x_lsb']:4.2f}/{cm['tot_16x_lsb']:4.2f} LSB | "
              f"{cm['snr_db_1x']:5.1f}/{cm['snr_db_4x']:5.1f}/{cm['snr_db_16x']:5.1f} dB | {cm['margin_sigma_4x']:7.1f} σ")

    print("\n--- Minimum Reliably Detectable Force (5-sigma Threshold) ---")
    for cname, md in default_22k["min_detectable_force_5sigma"].items():
        print(f"  {cname:22s}: Bare 1x/4x/16x = {md['1x']['min_force_bare_g']:5.2f} / {md['4x']['min_force_bare_g']:5.2f} / {md['16x']['min_force_bare_g']:5.2f} g | "
              f"20g-TPU-Preload 1x/4x/16x = {md['1x']['min_force_preloaded_g']:4.2f} / {md['4x']['min_force_preloaded_g']:4.2f} / {md['16x']['min_force_preloaded_g']:4.2f} g")

    mic_res = run_mic_openems_ngspice(pcb_emi)

    # Strip duplicated full_sweep inside trade list for compact JSON
    trade_compact = [{k: v for k, v in t.items() if k != "full_sweep"} for t in trade]
    out = dict(
        pcb_openems_transients=pcb_emi,
        inter_fsr_bleed_shock_uV=fsr_bleed_uV,
        adc1_sh_settling=adc_sh,
        revb2_22k_default=default_22k,
        pulldown_trade_study=trade_compact,
        mic_zts6216_openems=mic_res,
    )
    out_path = SIM_DIR / "openems_fsr_weak_signal_results.json"
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved Model 3 results -> {out_path.name}")


if __name__ == "__main__":
    main()
