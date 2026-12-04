//! Coherent HTTP/JSON/MJPEG robot server and OpenAI-compatible closed-loop agent runner.

pub mod agent;
pub mod api;
pub mod logging;
pub mod state;

pub use agent::{run_agent_loop, AgentLoopConfig, AgentStepOutcome};
pub use api::build_router;
pub use state::{AppState, RuntimeHandles};
