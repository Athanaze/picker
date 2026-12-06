//! Deterministic `MockServoBus` and `MockRoverSink` recording raw packets & timestamps.

use std::collections::BTreeMap;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use picker_core::{
    monotonic_us, CrashReason, JointTelemetry, ServoJointState, ROVER_NEUTRAL_US,
    SO101_MAX_SAFE_TICKS, SO101_MIN_SAFE_TICKS, STS3215_MAX_TORQUE_LIMIT,
};

use crate::actuator::RoverControlSink;
use crate::bus::{ServoBus, ServoError};
use crate::protocol::{
    encode_ping, encode_sync_write, encode_write, encode_write_pos_ex, ServoSeries,
    BROADCAST_TORQUE_ON, ESTOP_BROADCAST_TORQUE_OFF, REG_GOAL_POSITION_L, REG_TORQUE_ENABLE,
    REG_TORQUE_LIMIT_L,
};

#[derive(Debug, Clone, Copy)]
struct MockJointRecord {
    telemetry: JointTelemetry,
    speed_ticks: i16,
    torque_limit: u16,
    acc: u8,
    offline: bool,
}

impl MockJointRecord {
    fn new(series: ServoSeries, id: u8, center_ticks: u16) -> Self {
        let (voltage_v, current_ma, min_ticks, max_ticks) = match series {
            ServoSeries::Sts3215 => (12.2, 45.5, SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS),
            ServoSeries::Scs0009 => (7.4, 0.0, 0, 1023),
        };
        let mut telemetry = JointTelemetry::new(id, center_ticks);
        telemetry.voltage_v = voltage_v;
        telemetry.current_ma = current_ma;
        telemetry.temp_c = 28;
        telemetry.torque_enabled = true;
        telemetry.min_ticks = min_ticks;
        telemetry.max_ticks = max_ticks;
        telemetry.valid = true;
        Self {
            telemetry,
            speed_ticks: 0,
            torque_limit: 480,
            acc: 15,
            offline: false,
        }
    }

    fn set_pos(&mut self, series: ServoSeries, ticks: u16) {
        self.telemetry.pos_ticks = ticks;
        match series {
            ServoSeries::Sts3215 => {
                let d = ticks as f32 - 2048.0;
                self.telemetry.rad = d * (2.0 * std::f32::consts::PI / 4096.0);
                self.telemetry.deg = d * (360.0 / 4096.0);
            }
            ServoSeries::Scs0009 => {
                let deg = (ticks as f32 - 512.0) * (300.0 / 1024.0);
                self.telemetry.deg = deg;
                self.telemetry.rad = deg.to_radians();
            }
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecordedBusFrame {
    pub bytes: Vec<u8>,
    pub timestamp_us: u64,
    pub is_estop: bool,
}

/// Deterministic mock Feetech bus proving exact packet framing and lock-bypassing E-STOP preemption.
pub struct MockServoBus {
    series: ServoSeries,
    /// Normal motion command mutex — intentionally bypassed by `hard_stop_now()`!
    cmd_lock: Mutex<()>,
    joints: Mutex<BTreeMap<u8, MockJointRecord>>,
    /// Dedicated minimal lock for recording preemptive E-STOP frames independently of `cmd_lock`.
    estop_log: Mutex<Vec<RecordedBusFrame>>,
    cmd_log: Mutex<Vec<RecordedBusFrame>>,
    estop_fired: AtomicBool,
    estop_count: AtomicU64,
}

impl MockServoBus {
    pub fn new(series: ServoSeries, ids: &[u8], center_ticks: u16) -> Arc<Self> {
        let mut joints = BTreeMap::new();
        for &id in ids {
            joints.insert(id, MockJointRecord::new(series, id, center_ticks));
        }
        Arc::new(Self {
            series,
            cmd_lock: Mutex::new(()),
            joints: Mutex::new(joints),
            estop_log: Mutex::new(Vec::new()),
            cmd_log: Mutex::new(Vec::new()),
            estop_fired: AtomicBool::new(false),
            estop_count: AtomicU64::new(0),
        })
    }

    /// Acquires the normal motion lock for testing preemptive E-STOP while a normal command is busy!
    pub fn lock_normal_commands(&self) -> std::sync::MutexGuard<'_, ()> {
        self.cmd_lock.lock().expect("cmd_lock")
    }

    pub fn estop_count(&self) -> u64 {
        self.estop_count.load(Ordering::Acquire)
    }

    pub fn estop_frames(&self) -> Vec<RecordedBusFrame> {
        self.estop_log.lock().unwrap().clone()
    }

    pub fn command_frames(&self) -> Vec<RecordedBusFrame> {
        self.cmd_log.lock().unwrap().clone()
    }

    pub fn clear_command_frames(&self) {
        self.cmd_log.lock().unwrap().clear();
    }

    pub fn clear_estop_flag(&self) {
        self.estop_fired.store(false, Ordering::Release);
    }

    pub fn set_joint_current_ma(&self, id: u8, current_ma: f32) {
        if let Some(rec) = self.joints.lock().unwrap().get_mut(&id) {
            rec.telemetry.current_ma = current_ma;
        }
    }

    pub fn set_joint_status(&self, id: u8, status: u8) {
        if let Some(rec) = self.joints.lock().unwrap().get_mut(&id) {
            rec.telemetry.status = status;
        }
    }

    pub fn set_joint_telemetry(&self, id: u8, telemetry: JointTelemetry) {
        if let Some(rec) = self.joints.lock().unwrap().get_mut(&id) {
            rec.telemetry = telemetry;
        }
    }

    pub fn set_joint_offline(&self, id: u8, offline: bool) {
        if let Some(rec) = self.joints.lock().unwrap().get_mut(&id) {
            rec.offline = offline;
            rec.telemetry.valid = !offline;
        }
    }

    pub fn joint_torque_limit(&self, id: u8) -> Option<u16> {
        self.joints
            .lock()
            .unwrap()
            .get(&id)
            .map(|r| r.torque_limit)
    }

    pub fn joint_acc(&self, id: u8) -> Option<u8> {
        self.joints.lock().unwrap().get(&id).map(|r| r.acc)
    }
}

impl ServoBus for MockServoBus {
    fn series(&self) -> ServoSeries {
        self.series
    }

    fn ping(&self, id: u8) -> Result<bool, ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        let tx = encode_ping(id);
        self.cmd_log.lock().unwrap().push(RecordedBusFrame {
            bytes: tx.to_vec(),
            timestamp_us: monotonic_us(),
            is_estop: false,
        });
        Ok(self
            .joints
            .lock()
            .unwrap()
            .get(&id)
            .is_some_and(|r| !r.offline))
    }

    fn set_torque(&self, id: u8, enable: bool) -> Result<(), ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        let mut tx = [0u8; 8];
        let n = encode_write(id, REG_TORQUE_ENABLE, &[u8::from(enable)], &mut tx)
            .ok_or(ServoError::EncodeOverflow)?;
        self.cmd_log.lock().unwrap().push(RecordedBusFrame {
            bytes: tx[..n].to_vec(),
            timestamp_us: monotonic_us(),
            is_estop: false,
        });
        if let Ok(mut map) = self.joints.lock() {
            if id == crate::BROADCAST_ID {
                for rec in map.values_mut() {
                    rec.telemetry.torque_enabled = enable;
                }
            } else if let Some(rec) = map.get_mut(&id) {
                rec.telemetry.torque_enabled = enable;
            }
        }
        Ok(())
    }

    fn set_torque_all(&self, enabled: bool) -> Result<(), ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        let frame = if enabled {
            BROADCAST_TORQUE_ON.to_vec()
        } else {
            ESTOP_BROADCAST_TORQUE_OFF.to_vec()
        };
        self.cmd_log.lock().unwrap().push(RecordedBusFrame {
            bytes: frame,
            timestamp_us: monotonic_us(),
            is_estop: false,
        });
        if let Ok(mut map) = self.joints.lock() {
            for rec in map.values_mut() {
                rec.telemetry.torque_enabled = enabled;
            }
        }
        Ok(())
    }

    fn sync_write_targets(&self, targets: &[(u8, u16, u16)]) -> Result<(), ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        if targets.is_empty() {
            return Ok(());
        }
        let mut payloads = [[0u8; 6]; 16];
        let mut entries: Vec<(u8, &[u8])> = Vec::with_capacity(targets.len().min(16));
        for (i, &(_, pos, speed)) in targets.iter().take(16).enumerate() {
            let p = self.series.encode_u16(pos);
            let s = self.series.encode_u16(speed);
            payloads[i] = [p[0], p[1], 0, 0, s[0], s[1]];
        }
        for (i, &(id, _, _)) in targets.iter().take(16).enumerate() {
            entries.push((id, &payloads[i]));
        }
        let mut tx = [0u8; 256];
        let n = encode_sync_write(REG_GOAL_POSITION_L, 6, &entries, &mut tx)
            .ok_or(ServoError::EncodeOverflow)?;
        self.cmd_log.lock().unwrap().push(RecordedBusFrame {
            bytes: tx[..n].to_vec(),
            timestamp_us: monotonic_us(),
            is_estop: false,
        });

        let mut map = self.joints.lock().unwrap();
        for &(id, pos, speed) in targets {
            if let Some(rec) = map.get_mut(&id) {
                rec.set_pos(self.series, pos);
                rec.speed_ticks = speed as i16;
                rec.telemetry.torque_enabled = true;
            }
        }
        Ok(())
    }

    fn write_pos_ex(
        &self,
        id: u8,
        acc: u8,
        goal_ticks: u16,
        time_ms: u16,
        speed: u16,
        torque_limit: u16,
    ) -> Result<(), ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        let clamped_tq = torque_limit.min(STS3215_MAX_TORQUE_LIMIT);

        let mut tx_en = [0u8; 8];
        let n_en = encode_write(id, REG_TORQUE_ENABLE, &[0x01], &mut tx_en)
            .ok_or(ServoError::EncodeOverflow)?;
        let tq_bytes = self.series.encode_u16(clamped_tq);
        let mut tx_tq = [0u8; 9];
        let n_tq = encode_write(id, REG_TORQUE_LIMIT_L, &tq_bytes, &mut tx_tq)
            .ok_or(ServoError::EncodeOverflow)?;
        let mut tx_pos = [0u8; 16];
        let n_pos = encode_write_pos_ex(self.series, id, acc, goal_ticks, time_ms, speed, &mut tx_pos)
            .ok_or(ServoError::EncodeOverflow)?;

        {
            let mut log = self.cmd_log.lock().unwrap();
            let ts = monotonic_us();
            log.push(RecordedBusFrame {
                bytes: tx_en[..n_en].to_vec(),
                timestamp_us: ts,
                is_estop: false,
            });
            log.push(RecordedBusFrame {
                bytes: tx_tq[..n_tq].to_vec(),
                timestamp_us: ts,
                is_estop: false,
            });
            log.push(RecordedBusFrame {
                bytes: tx_pos[..n_pos].to_vec(),
                timestamp_us: ts,
                is_estop: false,
            });
        }

        if let Some(rec) = self.joints.lock().unwrap().get_mut(&id) {
            rec.set_pos(self.series, goal_ticks);
            rec.speed_ticks = speed as i16;
            rec.torque_limit = clamped_tq;
            rec.acc = acc;
            rec.telemetry.torque_enabled = true;
        }
        Ok(())
    }

    fn read_feedback(&self, id: u8) -> Result<ServoJointState, ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        let map = self.joints.lock().unwrap();
        let rec = map.get(&id).ok_or(ServoError::Timeout(id))?;
        if rec.offline {
            return Err(ServoError::Timeout(id));
        }
        Ok(rec.telemetry.to_servo_joint_state(rec.speed_ticks))
    }

    fn read_joint_telemetry(&self, id: u8) -> Result<JointTelemetry, ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        let map = self.joints.lock().unwrap();
        let rec = map.get(&id).ok_or(ServoError::Timeout(id))?;
        if rec.offline {
            return Err(ServoError::Timeout(id));
        }
        Ok(rec.telemetry)
    }

    fn hard_stop_now(&self, _reason: CrashReason) -> u64 {
        // Notice we NEVER touch `self.cmd_lock` -> guaranteed preemption even if another thread is mid-command!
        self.estop_fired.store(true, Ordering::SeqCst);
        self.estop_count.fetch_add(1, Ordering::Relaxed);
        let ts = monotonic_us();
        if let Ok(mut log) = self.estop_log.lock() {
            log.push(RecordedBusFrame {
                bytes: ESTOP_BROADCAST_TORQUE_OFF.to_vec(),
                timestamp_us: ts,
                is_estop: true,
            });
        }
        ts
    }
}

/// Deterministic mock corridor rover sink recording every PWM pulse & neutral E-STOP.
#[derive(Default)]
pub struct MockRoverSink {
    history: Mutex<Vec<(u16, u16, u64, bool)>>,
    last_throttle: std::sync::atomic::AtomicU16,
    last_steer: std::sync::atomic::AtomicU16,
}

impl MockRoverSink {
    pub fn new() -> Arc<Self> {
        let s = Arc::new(Self::default());
        s.last_throttle.store(ROVER_NEUTRAL_US, Ordering::Release);
        s.last_steer.store(ROVER_NEUTRAL_US, Ordering::Release);
        s
    }

    pub fn last_pwm(&self) -> (u16, u16) {
        (
            self.last_throttle.load(Ordering::Acquire),
            self.last_steer.load(Ordering::Acquire),
        )
    }

    pub fn history(&self) -> Vec<(u16, u16, u64, bool)> {
        self.history.lock().unwrap().clone()
    }
}

impl RoverControlSink for MockRoverSink {
    fn send_pwm(&self, throttle_us: u16, steer_us: u16) -> std::io::Result<()> {
        self.last_throttle.store(throttle_us, Ordering::Release);
        self.last_steer.store(steer_us, Ordering::Release);
        self.history
            .lock()
            .unwrap()
            .push((throttle_us, steer_us, monotonic_us(), false));
        Ok(())
    }

    fn hard_stop_neutral_now(&self) -> u64 {
        self.last_throttle.store(ROVER_NEUTRAL_US, Ordering::SeqCst);
        self.last_steer.store(ROVER_NEUTRAL_US, Ordering::SeqCst);
        let ts = monotonic_us();
        if let Ok(mut h) = self.history.lock() {
            h.push((ROVER_NEUTRAL_US, ROVER_NEUTRAL_US, ts, true));
        }
        ts
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[test]
    fn estop_preempts_while_normal_command_lock_is_held() {
        let bus = MockServoBus::new(ServoSeries::Sts3215, &[1, 2, 3, 4, 5, 6], 2048);

        // Hold normal motion lock on a background thread for 40 ms.
        let bus_bg = Arc::clone(&bus);
        let (locked_tx, locked_rx) = std::sync::mpsc::channel();
        let handle = std::thread::spawn(move || {
            let _hold = bus_bg.lock_normal_commands();
            locked_tx.send(()).unwrap();
            std::thread::sleep(Duration::from_millis(40));
        });
        locked_rx.recv().unwrap();

        // Dispatch E-STOP while normal motion lock is actively held!
        let t0 = monotonic_us();
        let dispatched_us = bus.hard_stop_now(CrashReason::ImuHardwareInt1);
        let latency_us = dispatched_us.saturating_sub(t0);
        assert!(
            latency_us < 200,
            "E-STOP blocked on normal lock! latency={} us",
            latency_us
        );
        assert_eq!(bus.estop_count(), 1);
        let frames = bus.estop_frames();
        assert_eq!(frames[0].bytes, ESTOP_BROADCAST_TORQUE_OFF);

        handle.join().unwrap();
    }
}
