//! Pure-Rust Feetech `STS3215` (SO-101 arm) & `SCS0009` (Amazing Hand) 1 Mbps half-duplex
//! serial protocol, soft joint/velocity clamping, corridor rover PWM sink, and pre-encoded
//! zero-allocation preemptive E-STOP (`< 200 us`).

pub mod actuator;
pub mod bus;
pub mod limits;
pub mod mock;
pub mod protocol;
pub mod pwm_cam_arm;

pub use actuator::{
    load_pose_ticks_from_json, ArmPoller, ArmPollerConfig, CompositeEstopSink, RobotActuator,
    RoverControlSink, DEFAULT_ARM_ACC, DEFAULT_ARM_POLL_HZ, DEFAULT_ARM_SPEED_TICKS,
    DEFAULT_ARM_TORQUE_LIMIT, DEFAULT_OVERCURRENT_MA, DEFAULT_REST_TICKS,
    DEFAULT_UPRIGHT_POSE_PATH, SOFT_HOLD_TORQUE_LIMIT,
};
pub use bus::{SerialServoBus, ServoBus, ServoBusConfig, ServoError};
pub use limits::{JointLimit, AMAZING_HAND_DEFAULT_LIMITS, SO101_DEFAULT_LIMITS};
pub use mock::{MockRoverSink, MockServoBus, RecordedBusFrame};
pub use pwm_cam_arm::{
    parse_cam_arm_pwm_spec, read_sysfs_u64, CamArmConfig, CamArmController, CamArmPwmSpec,
    PwmAxisConfig, PwmCamArmError, CAM_ARM_DEFAULT_MAX_PULSE_US, CAM_ARM_DEFAULT_MIN_PULSE_US,
    CAM_ARM_PWM_PERIOD_NS,
};
pub use protocol::{
    decode_sign_magnitude, decode_status_packet, decode_sts3215_telemetry, encode_ping,
    encode_read, encode_sync_read, encode_sync_write, encode_write, encode_write_pos_ex,
    feetech_checksum, ServoSeries, StatusPacket, BROADCAST_ID, BROADCAST_TORQUE_ON,
    ESTOP_BROADCAST_TORQUE_OFF, INST_ACTION, INST_PING, INST_READ, INST_REG_WRITE, INST_SYNC_READ,
    INST_SYNC_WRITE, INST_WRITE, REG_ACC, REG_GOAL_POSITION_L, REG_GOAL_SPEED_L, REG_GOAL_TIME_L,
    REG_LOCK, REG_MOVING, REG_PRESENT_CURRENT_L, REG_PRESENT_LOAD_L, REG_PRESENT_POSITION_L,
    REG_PRESENT_SPEED_L, REG_PRESENT_TEMP, REG_PRESENT_VOLTAGE, REG_SERVO_STATUS,
    REG_TORQUE_ENABLE, REG_TORQUE_LIMIT_L, STS3215_CURRENT_MA_PER_LSB, STS3215_TELEMETRY_LEN,
    STS3215_TELEMETRY_START_REG,
};
