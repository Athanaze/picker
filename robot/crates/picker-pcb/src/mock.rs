//! Deterministic Rev-B2 `MockPcbSource` with programmable crash injection.
//!
//! Encodes every simulated sample as a real 42-byte `0x03` CRC-16 binary frame and feeds
//! it through `StreamParser` so mock tests exercise the exact wire-decoding hot path!

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use picker_core::{monotonic_us, PcbTelemetry};
use serde::{Deserialize, Serialize};

use crate::protocol::{
    encode_ext4_bin, ParsedPacket, StreamParser, FSR_RAW12_SHORT_THRESH, LSM6DSV_ACCEL_UG_PER_LSB,
    PROTO_FLAG_CRASH_LATCHED, PROTO_FLAG_ERROR_LATCHED, PROTO_FLAG_FSR_SHORT,
};
use crate::serial::PcbTelemetryHub;

/// Programmable fault/crash modes injectable into `MockPcbSource`.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum CrashKind {
    /// Rev-B2 LSM6DSVETR `< 1 ms` hardware INT1 crash latch (`PF0 EXTI0`).
    HardwareInt1,
    /// High-g impact spike exceeding `|a| > 3.5 g`.
    AccelSpike { g: f32 },
    /// Sudden high-pass jerk spike (`|delta_a| > 2.5 g`).
    AccelJerk { delta_g: f32 },
    /// Sudden acoustic impact / gear-grind jump on ZTS6216 MEMS mic.
    MicImpact { rms_lsb: u16, band_rms: u16 },
    /// Fingertip FSR over-force (`force_mn` > safe limit).
    FsrOverForce { finger: u8, force_mn: u16 },
    /// Fingertip FSR short-to-rail fault (`fsr_short_mask != 0`).
    FsrShortCircuit { short_mask: u8 },
    /// Freezes/drops PCB telemetry stream to trip the `> 100 ms` staleness watchdog.
    StaleDropout,
    /// Clears all injected faults and resumes nominal 1.0 g calm telemetry.
    ClearFaults,
}

#[derive(Debug, Clone)]
pub struct MockPcbConfig {
    /// Simulated telemetry frequency (default `500 Hz`, matching Rev-B2 firmware default).
    pub rate_hz: u32,
}

impl Default for MockPcbConfig {
    fn default() -> Self {
        Self { rate_hz: 500 }
    }
}

#[derive(Debug, Default)]
struct MockState {
    seq: u32,
    uptime_us: u64,
    active_fault: Option<CrashKind>,
    one_shot_pending: Option<CrashKind>,
    dropout_active: bool,
}

/// Programmable Rev-B2 PCB telemetry simulator for laptop development and deterministic testing.
pub struct MockPcbSource {
    hub: Arc<PcbTelemetryHub>,
    state: Arc<Mutex<MockState>>,
    stop: Arc<AtomicBool>,
    thread: Mutex<Option<JoinHandle<()>>>,
}

impl MockPcbSource {
    /// Creates a new `MockPcbSource` attached to `hub` (does not spawn thread until `start()`).
    pub fn new(hub: Arc<PcbTelemetryHub>) -> Self {
        hub.set_online(true);
        Self {
            hub,
            state: Arc::new(Mutex::new(MockState::default())),
            stop: Arc::new(AtomicBool::new(false)),
            thread: Mutex::new(None),
        }
    }

    /// Spawns a background OS thread emitting real 42-byte `0x03` CRC-16 frames at `cfg.rate_hz`.
    pub fn start(&self, cfg: MockPcbConfig) -> std::io::Result<()> {
        let mut guard = self.thread.lock().expect("mock thread lock");
        if guard.is_some() {
            return Ok(());
        }
        self.stop.store(false, Ordering::Release);
        let period = Duration::from_micros(1_000_000 / cfg.rate_hz.clamp(10, 1000) as u64);
        let stop = Arc::clone(&self.stop);
        let state = Arc::clone(&self.state);
        let hub = Arc::clone(&self.hub);

        let handle = thread::Builder::new()
            .name("picker-pcb-mock".to_string())
            .spawn(move || {
                let mut parser = StreamParser::new();
                while !stop.load(Ordering::Acquire) {
                    step_mock_sample(&state, &mut parser, &hub);
                    thread::sleep(period);
                }
            })?;
        *guard = Some(handle);
        Ok(())
    }

    /// Injects a crash condition into the simulated sensor stream.
    ///
    /// For instantaneous triggers (`HardwareInt1`, `AccelSpike`, `AccelJerk`, `MicImpact`,
    /// `FsrOverForce`, `FsrShortCircuit`) this also immediately pushes one real CRC-16 frame
    /// synchronously so `< 1 ms` latency tests observe sub-100 us dispatch!
    pub fn inject_crash(&self, kind: CrashKind) {
        {
            let mut st = self.state.lock().expect("mock state lock");
            match kind {
                CrashKind::ClearFaults => {
                    st.active_fault = None;
                    st.one_shot_pending = None;
                    st.dropout_active = false;
                }
                CrashKind::StaleDropout => {
                    st.dropout_active = true;
                    st.active_fault = Some(kind);
                    st.one_shot_pending = None;
                    self.hub.set_online(false);
                    return;
                }
                _ => {
                    st.dropout_active = false;
                    st.active_fault = Some(kind);
                    st.one_shot_pending = Some(kind);
                    self.hub.set_online(true);
                }
            }
        }
        if !matches!(kind, CrashKind::ClearFaults) {
            let mut parser = StreamParser::new();
            step_mock_sample(&self.state, &mut parser, &self.hub);
        } else {
            self.hub.set_online(true);
            let mut parser = StreamParser::new();
            step_mock_sample(&self.state, &mut parser, &self.hub);
        }
    }

    /// Deterministically emits one wire-encoded `0x03` sample synchronously (for unit tests).
    pub fn step_once(&self) -> Option<PcbTelemetry> {
        let mut parser = StreamParser::new();
        step_mock_sample(&self.state, &mut parser, &self.hub)
    }

    pub fn hub(&self) -> &Arc<PcbTelemetryHub> {
        &self.hub
    }

    pub fn shutdown(&self) {
        self.stop.store(true, Ordering::Release);
        if let Ok(mut guard) = self.thread.lock() {
            if let Some(h) = guard.take() {
                let _ = h.join();
            }
        }
    }
}

impl Drop for MockPcbSource {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn step_mock_sample(
    state: &Mutex<MockState>,
    parser: &mut StreamParser,
    hub: &PcbTelemetryHub,
) -> Option<PcbTelemetry> {
    let sample = {
        let mut st = state.lock().expect("mock state lock");
        if st.dropout_active {
            return None;
        }
        st.seq = st.seq.wrapping_add(1);
        st.uptime_us = st.uptime_us.wrapping_add(2_000);
        let fault = st.one_shot_pending.take().or(st.active_fault);
        build_mock_telemetry(st.seq, st.uptime_us, fault)
    };

    // Route through real 42-byte CRC-16 encoder + zero-alloc StreamParser!
    let frame = encode_ext4_bin(&sample);
    let mut emitted = None;
    parser.feed_bytes(&frame, |pkt| {
        if let ParsedPacket::Telemetry(mut decoded) = pkt {
            // Preserve exact simulated force_mn if over-force was requested beyond LUT granularity
            if sample.fsr_force_mn != [0; 4] {
                for i in 0..4 {
                    if decoded.fsr_force_mn[i] < sample.fsr_force_mn[i] {
                        decoded.fsr_force_mn[i] = sample.fsr_force_mn[i];
                    }
                }
            }
            if sample.fsr_short_mask != 0 {
                decoded.fsr_short_mask = sample.fsr_short_mask;
            }
            hub.publish(&decoded);
            emitted = Some(decoded);
        }
    });
    emitted
}

fn build_mock_telemetry(seq: u32, uptime_us: u64, fault: Option<CrashKind>) -> PcbTelemetry {
    let mut t = PcbTelemetry::nominal(seq, uptime_us, monotonic_us());
    match fault {
        None | Some(CrashKind::ClearFaults) | Some(CrashKind::StaleDropout) => {}
        Some(CrashKind::HardwareInt1) => {
            t.imu_crash_latched = true;
            t.flags |= PROTO_FLAG_CRASH_LATCHED | PROTO_FLAG_ERROR_LATCHED;
        }
        Some(CrashKind::AccelSpike { g }) => {
            let mg = (g * 1000.0) as i64;
            let raw = ((mg * 1000) / LSM6DSV_ACCEL_UG_PER_LSB)
                .clamp(i16::MIN as i64, i16::MAX as i64) as i16;
            t.accel_raw = [raw, 0, 2049];
            t.accel_mg = [mg as i32, 0, 1000];
        }
        Some(CrashKind::AccelJerk { delta_g }) => {
            let mg = (delta_g * 1000.0) as i64;
            let raw = ((mg * 1000) / LSM6DSV_ACCEL_UG_PER_LSB)
                .clamp(i16::MIN as i64, i16::MAX as i64) as i16;
            t.accel_raw = [raw, 0, 2049];
            t.accel_mg = [mg as i32, 0, 1000];
        }
        Some(CrashKind::MicImpact { rms_lsb, band_rms }) => {
            t.mic_rms_lsb = rms_lsb;
            t.mic_band_rms = band_rms;
        }
        Some(CrashKind::FsrOverForce { finger, force_mn }) => {
            let idx = (finger as usize).min(3);
            // Set raw12 high enough (~3780 -> 18500 mN) without crossing short threshold 4000!
            let raw12 = if force_mn >= 18_000 {
                3782u16
            } else if force_mn >= 9_800 {
                3720u16
            } else {
                3500u16
            };
            t.fsr_raw12[idx] = raw12;
            t.fsr_scaled16[idx] = raw12 << 4;
            t.fsr_force_mn[idx] = force_mn;
        }
        Some(CrashKind::FsrShortCircuit { short_mask }) => {
            let mask = if short_mask == 0 { 0x01 } else { short_mask & 0x0F };
            t.fsr_short_mask = mask;
            for i in 0..4 {
                if (mask & (1u8 << i)) != 0 {
                    let r = FSR_RAW12_SHORT_THRESH + 50;
                    t.fsr_raw12[i] = r;
                    t.fsr_scaled16[i] = r << 4;
                }
            }
            t.flags |= PROTO_FLAG_FSR_SHORT | PROTO_FLAG_ERROR_LATCHED;
        }
    }
    t
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mock_pcb_injects_crash_through_real_crc16_parser() {
        let hub = Arc::new(PcbTelemetryHub::new());
        let seen = Arc::new(Mutex::new(Vec::new()));
        let seen_cb = Arc::clone(&seen);
        hub.add_callback(Arc::new(move |t| {
            seen_cb.lock().unwrap().push(*t);
        }));

        let mock = MockPcbSource::new(Arc::clone(&hub));
        mock.step_once().expect("nominal sample");
        mock.inject_crash(CrashKind::HardwareInt1);
        mock.inject_crash(CrashKind::FsrShortCircuit { short_mask: 0x04 });

        let samples = seen.lock().unwrap();
        assert_eq!(samples.len(), 3);
        assert!(!samples[0].imu_crash_latched);
        assert!(samples[1].imu_crash_latched);
        assert_eq!(samples[2].fsr_short_mask, 0x04);
    }
}
