//! Zero-allocation hand PCB telemetry and zero-copy camera frame types.

use std::sync::Arc;

use serde::{Deserialize, Serialize};

use crate::clock::monotonic_us;

/// Complete 4-tier telemetry snapshot from the STM32G431 Rev-B2 hand PCB.
///
/// Strictly `Copy` so it flows across the serial RX thread, lock-free ring,
/// and `< 1 ms` crash supervisor with zero heap allocation.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct PcbTelemetry {
    /// Monotonic firmware sample sequence number.
    pub seq: u32,
    /// STM32G431 TIM2 1 MHz device uptime timestamp (microseconds).
    pub uptime_us: u64,
    /// Host `CLOCK_MONOTONIC` receive timestamp (microseconds).
    pub recv_us: u64,
    /// 4x FSR400B 12-bit ADC readings ordered `[F1_Thumb, F2_Index, F3_Middle, F4_Ring]` (`0..=4095`).
    pub fsr_raw12: [u16; 4],
    /// 4x FSR400B 16-bit protocol scaled values (`raw12 << 4`, `0..=65520`).
    pub fsr_scaled16: [u16; 4],
    /// 4x FSR400B calibrated finger force in millinewtons (`1000 mN = 1.0 N`).
    pub fsr_force_mn: [u16; 4],
    /// Raw signed 16-bit LSM6DSVETR accelerometer counts (`+-16 g`, `0.488 mg/LSB`).
    pub accel_raw: [i16; 3],
    /// Raw signed 16-bit LSM6DSVETR gyroscope counts (`+-4000 dps`, `140 mdps/LSB`).
    pub gyro_raw: [i16; 3],
    /// Converted 3-axis acceleration in milli-g (`1000 mg = 1.0 g`).
    pub accel_mg: [i32; 3],
    /// Converted 3-axis angular velocity in milli-deg/s.
    pub gyro_mdps: [i32; 3],
    /// Rev-B2 LSM6DSVETR hardware `< 1 ms` INT1 impact latch (`PF0 EXTI0`, `4.0 g DUR=2`).
    pub imu_crash_latched: bool,
    /// ZTS6216 MEMS mic 32 kHz AC RMS floor in 12-bit LSBs.
    pub mic_rms_lsb: u16,
    /// ZTS6216 MEMS mic 1-6 kHz PdM/whine/impact band RMS in LSBs.
    pub mic_band_rms: u16,
    /// Analog supply rail VDDA in millivolts (nominal `~3300 mV`).
    pub vdda_mv: u16,
    /// USB VBUS supply rail in millivolts (nominal `~5000 mV`).
    pub vbus_mv: u16,
    /// STM32 die temperature in `0.1 degC` units (e.g. `312 = 31.2 C`).
    pub temp_c_x10: i16,
    /// Bitmask bits `0..3`: finger FSR short-to-rail fault (`raw12 > 4000`).
    pub fsr_short_mask: u8,
    /// Bitmask bits `0..3`: finger FSR open-circuit fault under expected contact.
    pub fsr_open_mask: u8,
    /// Raw firmware `PROTO_FLAG_*` bitfield.
    pub flags: u16,
    /// True if accelerometer saturated `+-16 g`.
    pub imu_saturated: bool,
    /// True if acoustic microphone clipped.
    pub mic_clipped: bool,
}

impl Default for PcbTelemetry {
    fn default() -> Self {
        Self::nominal(0, 0, monotonic_us())
    }
}

impl PcbTelemetry {
    /// Constructs a calm, stationary nominal Rev-B2 telemetry sample (`1.0 g` on Z, quiet mic, healthy rails).
    pub const fn nominal(seq: u32, uptime_us: u64, recv_us: u64) -> Self {
        Self {
            seq,
            uptime_us,
            recv_us,
            fsr_raw12: [0; 4],
            fsr_scaled16: [0; 4],
            fsr_force_mn: [0; 4],
            accel_raw: [0, 0, 2049], // 2049 * 0.488 mg = 1000 mg = 1.000 g
            gyro_raw: [0, 0, 0],
            accel_mg: [0, 0, 1000],
            gyro_mdps: [0, 0, 0],
            imu_crash_latched: false,
            mic_rms_lsb: 18,
            mic_band_rms: 12,
            vdda_mv: 3300,
            vbus_mv: 5000,
            temp_c_x10: 310,
            fsr_short_mask: 0,
            fsr_open_mask: 0,
            flags: 0,
            imu_saturated: false,
            mic_clipped: false,
        }
    }

    /// 3-axis acceleration in units of `g` (`9.80665 m/s^2`).
    #[inline]
    pub fn accel_g(&self) -> [f32; 3] {
        [
            self.accel_mg[0] as f32 * 0.001,
            self.accel_mg[1] as f32 * 0.001,
            self.accel_mg[2] as f32 * 0.001,
        ]
    }

    /// Euclidean acceleration magnitude `|a|` in units of `g`.
    #[inline]
    pub fn accel_norm_g(&self) -> f32 {
        let [ax, ay, az] = self.accel_g();
        (ax * ax + ay * ay + az * az).sqrt()
    }

    /// Peak force across all 4 fingertips in millinewtons alongside its finger index (`0..4`).
    #[inline]
    pub fn peak_fsr_mn(&self) -> (u8, u16) {
        let mut best_i = 0u8;
        let mut best_v = self.fsr_force_mn[0];
        let mut i = 1usize;
        while i < 4 {
            if self.fsr_force_mn[i] > best_v {
                best_v = self.fsr_force_mn[i];
                best_i = i as u8;
            }
            i += 1;
        }
        (best_i, best_v)
    }
}

/// Zero-copy MJPEG frame shared between capture threads, HTTP streaming clients, and the agent loop.
#[derive(Debug, Clone)]
pub struct CapturedFrame {
    /// Hardware-encoded JPEG bytes wrapped in `Arc` for O(1) zero-copy fan-out.
    pub jpeg: Arc<Vec<u8>>,
    /// Per-camera monotonically increasing frame counter.
    pub seq: u64,
    /// Host `CLOCK_MONOTONIC` capture timestamp in microseconds.
    pub capture_us: u64,
    /// Frame width in pixels.
    pub width: u32,
    /// Frame height in pixels.
    pub height: u32,
}

impl CapturedFrame {
    /// Checks JPEG SOI (`0xFF 0xD8`) and EOI (`0xFF 0xD9`) framing markers.
    #[inline]
    pub fn is_valid_jpeg_framed(&self) -> bool {
        let b = self.jpeg.as_slice();
        b.len() >= 4 && b[0] == 0xFF && b[1] == 0xD8 && b[b.len() - 2] == 0xFF && b[b.len() - 1] == 0xD9
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pcb_telemetry_is_copy_and_nominal_norm_is_one_g() {
        fn assert_copy<T: Copy>() {}
        assert_copy::<PcbTelemetry>();

        let t = PcbTelemetry::nominal(1, 1000, 2000);
        assert!((t.accel_norm_g() - 1.0).abs() < 1e-3);
        assert_eq!(t.peak_fsr_mn(), (0, 0));
    }

    #[test]
    fn captured_frame_clone_is_zero_copy() {
        let frame = CapturedFrame {
            jpeg: Arc::new(vec![0xFF, 0xD8, 0x00, 0xFF, 0xD9]),
            seq: 7,
            capture_us: 1234,
            width: 640,
            height: 480,
        };
        let cloned = frame.clone();
        assert!(Arc::ptr_eq(&frame.jpeg, &cloned.jpeg));
        assert!(cloned.is_valid_jpeg_framed());
    }
}
