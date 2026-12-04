//! Unoverridable `< 1 ms` crash E-STOP supervisor and motion watchdog.
//!
//! Runs completely outside any LLM or async executor lock: `SafetySupervisor::on_pcb_telemetry`
//! is invoked synchronously on the dedicated `picker-pcb` serial RX OS thread for every
//! 500-1000 Hz sample and triggers `EmergencyStopSink::hard_stop_now()` immediately.

pub mod config;
pub mod supervisor;

pub use config::{SafetyConfig, DEFAULT_CLEAR_TOKEN};
pub use supervisor::{SafetySupervisor, WatchdogHandle};
