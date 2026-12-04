//! Soft joint limits and velocity clamping for SO-101 (`STS3215`) and Amazing Hand (`SCS0009`).

use picker_core::{AMAZING_HAND_JOINT_COUNT, SO101_JOINT_COUNT};
use serde::{Deserialize, Serialize};

use crate::protocol::ServoSeries;

const STS3215_TICKS_PER_RAD: f32 = 4096.0 / (2.0 * std::f32::consts::PI);
const SCS0009_TICKS_PER_RAD: f32 = 1024.0 / (300.0 * std::f32::consts::PI / 180.0);

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct JointLimit {
    pub id: u8,
    pub series: ServoSeries,
    pub min_rad: f32,
    pub max_rad: f32,
    pub center_ticks: u16,
    pub max_ticks: u16,
    pub ticks_per_rad: f32,
    pub max_speed_ticks: u16,
}

impl JointLimit {
    /// Clamps `target_rad` into `[min_rad, max_rad]` and converts to hardware servo ticks.
    #[inline]
    pub fn clamp_rad_to_ticks(&self, target_rad: f32) -> (f32, u16) {
        let clamped_rad = if target_rad.is_finite() {
            target_rad.clamp(self.min_rad, self.max_rad)
        } else {
            0.0
        };
        let raw = self.center_ticks as f32 + clamped_rad * self.ticks_per_rad;
        let ticks = raw.round().clamp(0.0, self.max_ticks as f32) as u16;
        (clamped_rad, ticks)
    }

    /// Converts hardware servo ticks back to radians relative to `center_ticks`.
    #[inline]
    pub fn ticks_to_rad(&self, ticks: u16) -> f32 {
        (ticks as f32 - self.center_ticks as f32) / self.ticks_per_rad
    }

    /// Scales a `[0.0, 1.0]` speed fraction into a safe non-zero Feetech speed register value.
    #[inline]
    pub fn clamp_speed_ticks(&self, speed_fraction: f32) -> u16 {
        let frac = if speed_fraction.is_finite() {
            speed_fraction.clamp(0.05, 1.0)
        } else {
            0.25
        };
        ((self.max_speed_ticks as f32 * frac).round() as u16).clamp(1, self.max_speed_ticks)
    }
}

/// Canonical soft limits for the 6-DOF SO-101 arm (`STS3215`, IDs 1..=6).
pub const SO101_DEFAULT_LIMITS: [JointLimit; SO101_JOINT_COUNT] = [
    JointLimit {
        id: 1,
        series: ServoSeries::Sts3215,
        min_rad: -2.2,
        max_rad: 2.2,
        center_ticks: 2048,
        max_ticks: 4095,
        ticks_per_rad: STS3215_TICKS_PER_RAD,
        max_speed_ticks: 1600,
    },
    JointLimit {
        id: 2,
        series: ServoSeries::Sts3215,
        min_rad: -1.75,
        max_rad: 1.75,
        center_ticks: 2048,
        max_ticks: 4095,
        ticks_per_rad: STS3215_TICKS_PER_RAD,
        max_speed_ticks: 1400,
    },
    JointLimit {
        id: 3,
        series: ServoSeries::Sts3215,
        min_rad: -1.75,
        max_rad: 1.75,
        center_ticks: 2048,
        max_ticks: 4095,
        ticks_per_rad: STS3215_TICKS_PER_RAD,
        max_speed_ticks: 1400,
    },
    JointLimit {
        id: 4,
        series: ServoSeries::Sts3215,
        min_rad: -1.75,
        max_rad: 1.75,
        center_ticks: 2048,
        max_ticks: 4095,
        ticks_per_rad: STS3215_TICKS_PER_RAD,
        max_speed_ticks: 1600,
    },
    JointLimit {
        id: 5,
        series: ServoSeries::Sts3215,
        min_rad: -2.5,
        max_rad: 2.5,
        center_ticks: 2048,
        max_ticks: 4095,
        ticks_per_rad: STS3215_TICKS_PER_RAD,
        max_speed_ticks: 1800,
    },
    JointLimit {
        id: 6,
        series: ServoSeries::Sts3215,
        min_rad: -1.5,
        max_rad: 1.5,
        center_ticks: 2048,
        max_ticks: 4095,
        ticks_per_rad: STS3215_TICKS_PER_RAD,
        max_speed_ticks: 1800,
    },
];

/// Canonical soft limits for the 8-servo Amazing Hand (`SCS0009`, IDs 11..=18).
pub const AMAZING_HAND_DEFAULT_LIMITS: [JointLimit; AMAZING_HAND_JOINT_COUNT] = [
    hand_limit(11),
    hand_limit(12),
    hand_limit(13),
    hand_limit(14),
    hand_limit(15),
    hand_limit(16),
    hand_limit(17),
    hand_limit(18),
];

const fn hand_limit(id: u8) -> JointLimit {
    JointLimit {
        id,
        series: ServoSeries::Scs0009,
        min_rad: -1.5,
        max_rad: 1.5,
        center_ticks: 512,
        max_ticks: 1023,
        ticks_per_rad: SCS0009_TICKS_PER_RAD,
        max_speed_ticks: 800,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn joint_limit_clamps_radians_and_velocity() {
        let lim = SO101_DEFAULT_LIMITS[1];
        let (rad_hi, ticks_hi) = lim.clamp_rad_to_ticks(99.0);
        assert_eq!(rad_hi, lim.max_rad);
        assert!(ticks_hi <= lim.max_ticks);

        let (rad_lo, ticks_lo) = lim.clamp_rad_to_ticks(-99.0);
        assert_eq!(rad_lo, lim.min_rad);
        assert!(ticks_lo < lim.center_ticks);

        assert_eq!(lim.clamp_speed_ticks(2.5), lim.max_speed_ticks);
        assert!(lim.clamp_speed_ticks(0.0) >= 1);
    }
}
