//! Pure-Rust Feetech `STS3215` (SO-101 arm) & `SCS0009` (Amazing Hand) 1 Mbps half-duplex
//! serial protocol, soft joint/velocity clamping, corridor rover PWM sink, and pre-encoded
//! zero-allocation preemptive E-STOP (`< 200 us`).

pub mod actuator;
pub mod bus;
pub mod limits;
pub mod mock;
pub mod protocol;

pub use actuator::{CompositeEstopSink, RobotActuator, RoverControlSink};
pub use bus::{SerialServoBus, ServoBus, ServoBusConfig, ServoError};
pub use limits::{JointLimit, AMAZING_HAND_DEFAULT_LIMITS, SO101_DEFAULT_LIMITS};
pub use mock::{MockRoverSink, MockServoBus, RecordedBusFrame};
pub use protocol::{
    decode_status_packet, encode_ping, encode_read, encode_sync_read, encode_sync_write,
    encode_write, feetech_checksum, ServoSeries, StatusPacket, BROADCAST_ID,
    ESTOP_BROADCAST_TORQUE_OFF, INST_ACTION, INST_PING, INST_READ, INST_REG_WRITE, INST_SYNC_READ,
    INST_SYNC_WRITE, INST_WRITE, REG_GOAL_POSITION_L, REG_GOAL_SPEED_L, REG_GOAL_TIME_L,
    REG_PRESENT_LOAD_L, REG_PRESENT_POSITION_L, REG_PRESENT_SPEED_L, REG_PRESENT_TEMP,
    REG_PRESENT_VOLTAGE, REG_TORQUE_ENABLE,
};
