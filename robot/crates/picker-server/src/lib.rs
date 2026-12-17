//! Coherent HTTP/JSON/MJPEG/WebSocket robot server, embedded Mission Control UI,
//! and OpenAI-compatible closed-loop agent runner.

pub mod agent;
pub mod api;
pub mod logging;
pub mod recorder;
pub mod state;
pub mod sysmon;
pub mod ws;

pub use agent::{
    run_agent_loop, AgentConfigUpdate, AgentController, AgentLoopConfig, AgentStatus,
    AgentStepOutcome, AgentStepResponse,
};
pub use api::build_router;
pub use recorder::{Recorder, RecordingMeta, RecordingSeries};
pub use state::{AppState, EstopTelemetry, RuntimeHandles, StateResponse};
pub use sysmon::{SystemMonitor, SystemSnapshot};
