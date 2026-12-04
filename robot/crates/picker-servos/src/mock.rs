//! Deterministic `MockServoBus` and `MockRoverSink` recording raw packets & timestamps.

use std::collections::BTreeMap;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use picker_core::{monotonic_us, CrashReason, ServoJointState, ROVER_NEUTRAL_US};

use crate::actuator::RoverControlSink;
use crate::bus::{ServoBus, ServoError};
use crate::protocol::{
    encode_ping, encode_sync_write, encode_write, ServoSeries, ESTOP_BROADCAST_TORQUE_OFF,
    REG_GOAL_POSITION_L, REG_TORQUE_ENABLE,
};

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
    joints: Mutex<BTreeMap<u8, ServoJointState>>,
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
            let mut st = ServoJointState::new(id, center_ticks);
            st.online = true;
            st.torque_enabled = true;
            joints.insert(id, st);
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

    pub fn clear_estop_flag(&self) {
        self.estop_fired.store(false, Ordering::Release);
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
        Ok(self.joints.lock().unwrap().contains_key(&id))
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
                for st in map.values_mut() {
                    st.torque_enabled = enable;
                }
            } else if let Some(st) = map.get_mut(&id) {
                st.torque_enabled = enable;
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
            if let Some(st) = map.get_mut(&id) {
                st.position_ticks = pos;
                st.speed_ticks = speed as i16;
                st.torque_enabled = true;
            }
        }
        Ok(())
    }

    fn read_feedback(&self, id: u8) -> Result<ServoJointState, ServoError> {
        let _g = self.cmd_lock.lock().expect("cmd_lock");
        self.joints
            .lock()
            .unwrap()
            .get(&id)
            .copied()
            .ok_or(ServoError::Timeout(id))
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
