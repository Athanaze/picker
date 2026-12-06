//! Zero-allocation STM32G431 Rev-B2 hand PCB protocol parser, pure-Rust Linux serial
//! reader (`termios`, zero C library deps), and deterministic `MockPcbSource`.
//!
//! Wire framing is bit-exact against:
//! - `hardware/fsr_usb_stm32g431/firmware/inc/protocol.h`
//! - `hardware/fsr_usb_stm32g431/firmware/src/protocol.c`
//! - `hardware/host/fsr_hand/protocol.py`

pub mod crc16;
pub mod mock;
pub mod protocol;
pub mod serial;

pub use crc16::crc16_ccitt_false;
pub use mock::{CrashKind, MockPcbConfig, MockPcbSource};
pub use protocol::{
    encode_ext4_bin, encode_sample_bin, encode_sample_csv, encode_text_bin, eval_default_fsr_lut_mn,
    ParsedPacket, ParserStats, PcbStatusJson, StreamParser, FSR_FULL_SCALE_16B,
    FSR_RAW12_SHORT_THRESH, LSM6DSV_ACCEL_UG_PER_LSB, LSM6DSV_GYRO_MDPS_PER_LSB,
    PROTO_EXT4_FRAME_LEN, PROTO_EXT4_PAYLOAD_LEN, PROTO_FLAG_ADC_ERR, PROTO_FLAG_CRASH_LATCHED,
    PROTO_FLAG_ERROR_LATCHED, PROTO_FLAG_FSR_OPEN, PROTO_FLAG_FSR_SHORT, PROTO_FLAG_IMU_SAT,
    PROTO_FLAG_MIC_CLIP, PROTO_FLAG_RESTART, PROTO_FRAME_EXT4, PROTO_FRAME_SAMPLE,
    PROTO_FRAME_TEXT, PROTO_SAMPLE_FRAME_LEN, PROTO_SAMPLE_PAYLOAD_LEN, PROTO_SYNC0, PROTO_SYNC1,
};
pub use serial::{
    is_hand_pcb_tty, is_known_hand_pcb_vid_pid, read_tty_usb_vid_pid, PcbCallback,
    PcbReaderConfig, PcbReaderHandle, PcbSerialError, PcbTelemetryHub, DEFAULT_PCB_DEVICE,
    KNOWN_HAND_PCB_VID_PIDS,
};

#[cfg(test)]
mod core_serde_contract_tests {
    use picker_core::{ArmHandState, ArmPreset, RobotAction, SO101_JOINT_COUNT};

    #[test]
    fn mission_control_robot_action_and_arm_hand_state_serde_contract() {
        let move_ticks = RobotAction::MoveArmTicks {
            ticks: [Some(2047), None, Some(2081), None, None, None],
            speed: Some(220),
            torque_limit: Some(480),
        };
        let mt_json = serde_json::to_string(&move_ticks).unwrap();
        assert!(mt_json.contains(r#""type":"move_arm_ticks""#));
        assert_eq!(serde_json::from_str::<RobotAction>(&mt_json).unwrap(), move_ticks);

        let mt_minimal = r#"{"type":"move_arm_ticks","ticks":[2047,null,null,null,null,null]}"#;
        assert_eq!(
            serde_json::from_str::<RobotAction>(mt_minimal).unwrap(),
            RobotAction::MoveArmTicks {
                ticks: [Some(2047), None, None, None, None, None],
                speed: None,
                torque_limit: None,
            }
        );

        let relax = RobotAction::SetArmTorque { enabled: false };
        assert_eq!(
            serde_json::to_string(&relax).unwrap(),
            r#"{"type":"set_arm_torque","enabled":false}"#
        );
        assert_eq!(
            serde_json::from_str::<RobotAction>(r#"{"type":"set_arm_torque","enabled":false}"#)
                .unwrap(),
            relax
        );

        let upright = RobotAction::GoPreset {
            preset: ArmPreset::Upright,
        };
        assert_eq!(
            serde_json::to_string(&upright).unwrap(),
            r#"{"type":"go_preset","preset":"upright"}"#
        );
        assert_eq!(
            serde_json::from_str::<RobotAction>(r#"{"type":"go_preset","preset":"rest"}"#).unwrap(),
            RobotAction::GoPreset {
                preset: ArmPreset::Rest
            }
        );

        // Verify ArmHandState round-trip AND backwards-compatible deserialization when new fields are omitted.
        let full = ArmHandState::idle(12345);
        let mut val = serde_json::to_value(full).unwrap();
        assert_eq!(val["arm_joints"].as_array().unwrap().len(), SO101_JOINT_COUNT);
        assert_eq!(val["arm_connected"], false);
        assert_eq!(val["arm_torque_enabled"], false);
        let obj = val.as_object_mut().unwrap();
        obj.remove("arm_joints");
        obj.remove("arm_connected");
        obj.remove("arm_torque_enabled");
        let legacy_parsed: ArmHandState = serde_json::from_value(val).unwrap();
        assert_eq!(legacy_parsed, full);
    }
}
