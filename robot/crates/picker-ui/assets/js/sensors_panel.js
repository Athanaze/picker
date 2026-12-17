// Rev-B2 Hand PCB & Crash Telemetry Panel
// 4x FSR400B tactile force bars, LSM6DSVETR 3-axis accel + jerk + INT1 latch LED,
// MK1 acoustic mic RMS/peak meters, PCB online/age telemetry, and mock crash injector.

import { apiPostJson, showToast } from "/ui/telemetry_ws.js";

const FINGER_LABELS = ["F1 Thumb", "F2 Index", "F3 Middle", "F4 Ring"];
const FSR_MAX_N = 20.0;
const ACCEL_BAR_MAX_G = 8.0;
const GYRO_BAR_MAX_DPS = 500.0;
const MIC_BAR_MAX_LSB = 1024;

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function buildMockCrashPayload(kindKey) {
  switch (kindKey) {
    case "hardware_int1":
      return { kind: "hardware_int1" };
    case "accel_spike":
      return { kind: "accel_spike", g: 5.0 };
    case "accel_jerk":
      return { kind: "accel_jerk", delta_g: 4.0 };
    case "fsr_over_force":
      return { kind: "fsr_over_force", finger: 0, force_mn: 19000 };
    case "mic_impact":
      return { kind: "mic_impact", rms_lsb: 850, band_rms: 700 };
    case "stale_dropout":
      return { kind: "stale_dropout" };
    default:
      return { kind: "hardware_int1" };
  }
}

export class SensorsPanel {
  constructor({ onCrashSimulated }) {
    this.onCrashSimulated = onCrashSimulated;

    this.elLed = document.getElementById("pcb-led");
    this.elStatusPill = document.getElementById("pcb-status-pill");
    this.elAgePill = document.getElementById("pcb-age-pill");
    this.elCrcPill = document.getElementById("pcb-crc-pill");
    this.elRxCount = document.getElementById("pcb-rx-count");
    this.elVdda = document.getElementById("pcb-vdda");
    this.elVbus = document.getElementById("pcb-vbus");
    this.elTemp = document.getElementById("pcb-temp");

    this.elFsrBars = document.getElementById("fsr-bars");
    this.elFsrFaultPill = document.getElementById("fsr-fault-pill");

    this.elInt1Pill = document.getElementById("imu-int1-pill");
    this.elAxBar = document.getElementById("imu-ax-bar");
    this.elAyBar = document.getElementById("imu-ay-bar");
    this.elAzBar = document.getElementById("imu-az-bar");
    this.elAxVal = document.getElementById("imu-ax-val");
    this.elAyVal = document.getElementById("imu-ay-val");
    this.elAzVal = document.getElementById("imu-az-val");
    this.elNormVal = document.getElementById("imu-norm-val");
    this.elGxBar = document.getElementById("imu-gx-bar");
    this.elGyBar = document.getElementById("imu-gy-bar");
    this.elGzBar = document.getElementById("imu-gz-bar");
    this.elGxVal = document.getElementById("imu-gx-val");
    this.elGyVal = document.getElementById("imu-gy-val");
    this.elGzVal = document.getElementById("imu-gz-val");
    this.elRateVal = document.getElementById("imu-rate-val");

    this.elDiagPost = document.getElementById("pcb-diag-post");
    this.elDiagImu = document.getElementById("pcb-diag-imu");
    this.elDiagMic = document.getElementById("pcb-diag-mic");
    this.elDiagI2c = document.getElementById("pcb-diag-i2c");
    this.elJerkVal = document.getElementById("imu-jerk-val");
    this.elJerkPeak = document.getElementById("imu-jerk-peak");

    this.elMicClipPill = document.getElementById("mic-clip-pill");
    this.elMicRmsBar = document.getElementById("mic-rms-bar");
    this.elMicRmsPeak = document.getElementById("mic-rms-peak-mark");
    this.elMicRmsVal = document.getElementById("mic-rms-val");
    this.elMicBandBar = document.getElementById("mic-band-bar");
    this.elMicBandPeak = document.getElementById("mic-band-peak-mark");
    this.elMicBandVal = document.getElementById("mic-band-val");

    this.elMockBox = document.getElementById("mock-crash-box");
    this.elMockKind = document.getElementById("mock-crash-kind");
    this.elBtnSimCrash = document.getElementById("btn-sim-crash");

    // Client-side jerk & decaying peak trackers
    this.prevAccel = null;
    this.prevSeq = null;
    this.lastJerkG = 0;
    this.peakJerkG = 0;
    this.micRmsPeak = 0;
    this.micBandPeak = 0;

    this.fsrRows = [];
    this.buildFsrBars();
    this.bindMockControls();
  }

  buildFsrBars() {
    this.elFsrBars.textContent = "";
    for (let i = 0; i < FINGER_LABELS.length; i += 1) {
      const row = document.createElement("div");
      row.className = "fsr-row mono";

      const name = document.createElement("span");
      name.className = "fsr-name";
      name.textContent = FINGER_LABELS[i];

      const track = document.createElement("div");
      track.className = "bar-track";
      const fill = document.createElement("div");
      fill.className = "bar-fill bar-cyan";
      track.appendChild(fill);

      const readout = document.createElement("span");
      readout.className = "fsr-readout";
      const forceEl = document.createElement("strong");
      forceEl.textContent = "0.00 N";
      const adcEl = document.createElement("span");
      adcEl.className = "fsr-adc";
      adcEl.textContent = " (0)";
      readout.append(forceEl, adcEl);

      row.append(name, track, readout);
      this.elFsrBars.appendChild(row);
      this.fsrRows.push({ fill, forceEl, adcEl });
    }
  }

  bindMockControls() {
    this.elBtnSimCrash.addEventListener("click", async () => {
      const kindKey = this.elMockKind.value;
      const payload = buildMockCrashPayload(kindKey);
      this.elBtnSimCrash.disabled = true;
      try {
        const res = await apiPostJson("/mock/crash", payload);
        if (res.ok) {
          const lat = res.data?.crash?.latency_us;
          const latStr = typeof lat === "number" ? ` (${lat} µs)` : "";
          showToast(`Simulated ${kindKey} crash${latStr}`, "danger", 3500);
          if (this.onCrashSimulated) this.onCrashSimulated(res.data?.crash || null);
        } else {
          const detail = res.data?.detail || `HTTP ${res.status}`;
          showToast(`Simulate crash failed: ${detail}`, "warn", 3000);
        }
      } catch (err) {
        showToast(`Simulate crash error: ${err.message}`, "danger", 3000);
      } finally {
        this.elBtnSimCrash.disabled = false;
      }
    });
  }

  setBipolarBar(el, valueG, maxAbs = ACCEL_BAR_MAX_G, warnAt = 2.0, dangerAt = 3.5) {
    const frac = clamp(valueG / maxAbs, -1, 1);
    const pct = Math.abs(frac) * 50;
    el.style.width = `${pct}%`;
    el.style.left = frac >= 0 ? "50%" : `${50 - pct}%`;
    el.className =
      Math.abs(valueG) >= dangerAt
        ? "bar-fill bar-danger"
        : Math.abs(valueG) >= warnAt
          ? "bar-fill bar-amber"
          : "bar-fill bar-cyan";
  }

  setPill(el, text, kind) {
    if (el.textContent !== text) el.textContent = text;
    const cls = `pill pill-${kind} mono`;
    if (el.className !== cls) el.className = cls;
  }

  updateDiagnostics(st, online) {
    if (!st || !online) {
      this.setPill(this.elDiagPost, "STATUS --", "neutral");
      this.setPill(this.elDiagImu, "IMU --", "neutral");
      this.setPill(this.elDiagMic, "MIC --", "neutral");
      this.setPill(this.elDiagI2c, "QWIIC --", "neutral");
      return;
    }
    this.setPill(this.elDiagPost, st.pass ? "SELF-TEST PASS" : "SELF-TEST FAIL", st.pass ? "ok" : "danger");
    const who = st.imu_who_am_i_hex || "?";
    this.setPill(this.elDiagImu, `IMU ${who} ${st.imu_ok ? "OK" : "CHECK"}`, st.imu_ok ? "ok" : "warn");
    this.setPill(
      this.elDiagMic,
      `MIC ${st.mic_ok ? "OK" : "FAIL"} ${st.mic_gain_x ?? ""}x`,
      st.mic_ok ? "ok" : "danger"
    );
    const addrs = Array.isArray(st.i2c_addrs) ? st.i2c_addrs : [];
    const devs = addrs.length
      ? addrs.map((a) => `0x${a.toString(16).padStart(2, "0")}`).join(" ")
      : "no devices";
    this.setPill(this.elDiagI2c, `QWIIC ${st.i2c_ok ? devs : "BUS FAULT"}`, st.i2c_ok ? "ok" : "danger");
  }

  update(telemetry) {
    // Show Simulate Crash box ONLY in mock mode
    this.elMockBox.classList.toggle("hidden", telemetry.mode !== "mock");

    const online = telemetry.pcbOnline;
    this.elLed.className = online ? "panel-dot dot-ok" : "panel-dot dot-danger";
    this.elStatusPill.textContent = online ? "ONLINE" : "OFFLINE";
    this.elStatusPill.className = online ? "pill pill-ok mono" : "pill pill-danger mono";

    const ageUs = telemetry.estop.pcbAgeUs;
    if (typeof ageUs === "number" && online) {
      const ageMs = ageUs / 1000;
      this.elAgePill.textContent =
        ageMs < 1 ? `AGE ${ageUs} µs` : `AGE ${ageMs.toFixed(1)} ms`;
      this.elAgePill.className =
        ageMs > 100
          ? "pill pill-danger mono"
          : ageMs > 40
            ? "pill pill-warn mono"
            : "pill pill-ok mono";
    } else {
      this.elAgePill.textContent = "AGE -- ms";
      this.elAgePill.className = "pill pill-neutral mono";
    }

    const badCrc = telemetry.pcbBadCrc ?? 0;
    this.elCrcPill.textContent = `CRC ${badCrc}`;
    this.elCrcPill.className = badCrc > 0 ? "pill pill-danger mono" : "pill pill-neutral mono";
    this.elRxCount.textContent = String(telemetry.pcbRxSamples ?? 0);
    this.updateDiagnostics(telemetry.pcbStatus, online);

    const pcb = telemetry.pcb;
    if (!pcb) return;

    this.elVdda.textContent = `${((pcb.vdda_mv ?? 0) / 1000).toFixed(2)} V`;
    this.elVbus.textContent = `${((pcb.vbus_mv ?? 0) / 1000).toFixed(2)} V`;
    this.elTemp.textContent = `${((pcb.temp_c_x10 ?? 0) / 10).toFixed(1)}°C`;

    // 4x FSR400B Tactile Bars
    const forcesMn = Array.isArray(pcb.fsr_force_mn) ? pcb.fsr_force_mn : [0, 0, 0, 0];
    const raw12 = Array.isArray(pcb.fsr_raw12) ? pcb.fsr_raw12 : [0, 0, 0, 0];
    const shortMask = pcb.fsr_short_mask ?? 0;
    const openMask = pcb.fsr_open_mask ?? 0;

    for (let i = 0; i < 4; i += 1) {
      const row = this.fsrRows[i];
      const forceN = (forcesMn[i] ?? 0) / 1000;
      const adc = raw12[i] ?? 0;
      const isShort = Boolean(shortMask & (1 << i));
      const isOpen = Boolean(openMask & (1 << i));

      const pct = clamp((forceN / FSR_MAX_N) * 100, 0, 100);
      row.fill.style.width = `${pct}%`;
      row.fill.className =
        isShort || forceN >= 15
          ? "bar-fill bar-danger"
          : isOpen || forceN >= 8
            ? "bar-fill bar-amber"
            : "bar-fill bar-ok";
      row.forceEl.textContent = `${forceN.toFixed(2)} N`;
      row.adcEl.textContent = isShort
        ? " SHORT!"
        : isOpen
          ? " OPEN"
          : ` (${adc})`;
    }

    if (shortMask !== 0) {
      this.elFsrFaultPill.textContent = `SHORT 0x${shortMask.toString(16).toUpperCase()}`;
      this.elFsrFaultPill.className = "pill pill-danger pill-pulse mono";
    } else if (openMask !== 0) {
      this.elFsrFaultPill.textContent = `OPEN 0x${openMask.toString(16).toUpperCase()}`;
      this.elFsrFaultPill.className = "pill pill-warn mono";
    } else {
      this.elFsrFaultPill.textContent = "OK";
      this.elFsrFaultPill.className = "pill pill-ok mono";
    }

    // LSM6DSVETR 3-Axis Accel + Jerk + INT1 Latch
    const accelMg = Array.isArray(pcb.accel_mg) ? pcb.accel_mg : [0, 0, 1000];
    const ax = accelMg[0] / 1000;
    const ay = accelMg[1] / 1000;
    const az = accelMg[2] / 1000;
    const normG = Math.hypot(ax, ay, az);

    if (typeof pcb.accel_jerk_g === "number") {
      this.lastJerkG = pcb.accel_jerk_g;
    } else if (this.prevAccel !== null && pcb.seq !== this.prevSeq) {
      this.lastJerkG = Math.hypot(
        ax - this.prevAccel[0],
        ay - this.prevAccel[1],
        az - this.prevAccel[2]
      );
    }
    this.prevAccel = [ax, ay, az];
    this.prevSeq = pcb.seq;
    this.peakJerkG = Math.max(this.lastJerkG, this.peakJerkG * 0.94);

    this.setBipolarBar(this.elAxBar, ax);
    this.setBipolarBar(this.elAyBar, ay);
    this.setBipolarBar(this.elAzBar, az);
    this.elAxVal.textContent = `${ax >= 0 ? "+" : ""}${ax.toFixed(2)} g`;
    this.elAyVal.textContent = `${ay >= 0 ? "+" : ""}${ay.toFixed(2)} g`;
    this.elAzVal.textContent = `${az >= 0 ? "+" : ""}${az.toFixed(2)} g`;

    this.elNormVal.textContent = `${normG.toFixed(2)} g`;
    this.elNormVal.className =
      normG >= 3.5 ? "kv-v danger" : normG >= 2.2 ? "kv-v warn" : "kv-v";
    this.elJerkVal.textContent = `${this.lastJerkG.toFixed(2)} g`;
    this.elJerkVal.className =
      this.lastJerkG >= 2.5 ? "kv-v danger" : this.lastJerkG >= 1.2 ? "kv-v warn" : "kv-v";
    this.elJerkPeak.textContent = `${this.peakJerkG.toFixed(2)} g`;

    // LSM6DSVETR 3-axis gyro (bias-corrected by picker-pcb using firmware STATUS bias)
    const gyroMdps = Array.isArray(pcb.gyro_mdps) ? pcb.gyro_mdps : [0, 0, 0];
    const gyroEls = [
      [this.elGxBar, this.elGxVal],
      [this.elGyBar, this.elGyVal],
      [this.elGzBar, this.elGzVal],
    ];
    for (let i = 0; i < 3; i += 1) {
      const dps = (gyroMdps[i] ?? 0) / 1000;
      this.setBipolarBar(gyroEls[i][0], dps, GYRO_BAR_MAX_DPS, 200, 400);
      gyroEls[i][1].textContent = `${dps >= 0 ? "+" : ""}${dps.toFixed(1)} °/s`;
    }
    const rateDps = Math.hypot(gyroMdps[0] ?? 0, gyroMdps[1] ?? 0, gyroMdps[2] ?? 0) / 1000;
    this.elRateVal.textContent = `${rateDps.toFixed(1)} °/s`;

    if (pcb.imu_crash_latched) {
      this.elInt1Pill.textContent = "INT1 LATCHED";
      this.elInt1Pill.className = "pill pill-danger pill-pulse mono";
    } else if (pcb.imu_saturated) {
      this.elInt1Pill.textContent = "IMU SATURATED";
      this.elInt1Pill.className = "pill pill-warn mono";
    } else {
      this.elInt1Pill.textContent = "INT1 CLEAR";
      this.elInt1Pill.className = "pill pill-ok mono";
    }

    // MK1 Acoustic Mic RMS + Band Peak
    const rms = pcb.mic_rms_lsb ?? 0;
    const band = pcb.mic_band_rms ?? 0;
    this.micRmsPeak = Math.max(rms, this.micRmsPeak * 0.92);
    this.micBandPeak = Math.max(band, this.micBandPeak * 0.92);

    const rmsPct = clamp((rms / MIC_BAR_MAX_LSB) * 100, 0, 100);
    const bandPct = clamp((band / MIC_BAR_MAX_LSB) * 100, 0, 100);
    const rmsPeakPct = clamp((this.micRmsPeak / MIC_BAR_MAX_LSB) * 100, 0, 99);
    const bandPeakPct = clamp((this.micBandPeak / MIC_BAR_MAX_LSB) * 100, 0, 99);

    this.elMicRmsBar.style.width = `${rmsPct}%`;
    this.elMicRmsBar.className =
      rms >= 650 ? "bar-fill bar-danger" : rms >= 300 ? "bar-fill bar-amber" : "bar-fill bar-cyan";
    this.elMicRmsPeak.style.left = `${rmsPeakPct}%`;
    this.elMicRmsVal.textContent = String(rms);

    this.elMicBandBar.style.width = `${bandPct}%`;
    this.elMicBandBar.className =
      band >= 500 ? "bar-fill bar-danger" : band >= 220 ? "bar-fill bar-amber" : "bar-fill bar-ok";
    this.elMicBandPeak.style.left = `${bandPeakPct}%`;
    this.elMicBandVal.textContent = String(band);

    if (pcb.mic_clipped) {
      this.elMicClipPill.textContent = "CLIPPED";
      this.elMicClipPill.className = "pill pill-danger pill-pulse mono";
    } else if (rms >= 400 || band >= 300) {
      this.elMicClipPill.textContent = "LOUD";
      this.elMicClipPill.className = "pill pill-warn mono";
    } else {
      this.elMicClipPill.textContent = "NOMINAL";
      this.elMicClipPill.className = "pill pill-ok mono";
    }
  }

  dispose() {
    // no active timers
  }
}
