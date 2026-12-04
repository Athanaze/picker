//! Built-in OpenAI-compatible closed-loop vision-language robot controller.
//!
//! Supports BOTH:
//! - **Local mode**: grabs zero-copy latest JPEG frames + compact sensor JSON directly from
//!   `AppState`, sends OpenAI `/v1/chat/completions` with base64 images + JSON action schema,
//!   and executes returned actions through `SafetySupervisor` while the crash supervisor guards
//!   continuously in parallel.
//! - **Remote Pi mode (`--remote-pi http://picker-pi:8080`)**: runs on a fast laptop talking
//!   to `picker-server` on the Raspberry Pi over Tailscale!

use std::sync::Arc;
use std::time::Duration;

use base64::Engine;
use picker_core::{monotonic_us, RobotAction, SafetyError};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use thiserror::Error;
use tracing::{info, warn};

use crate::api::StateResponse;
use crate::state::AppState;

const DEFAULT_SYSTEM_PROMPT: &str = "You are a real-time robot controller for the Picker SO-101 arm, Amazing Hand, and corridor rover. Return ONLY a single valid JSON RobotAction object matching the schema: {\"type\":\"move_arm_delta\",\"delta_rad\":[0,0,0,0,0,0],\"speed_fraction\":0.25} or {\"type\":\"set_hand\",\"joints_rad\":[0,0,0,0,0,0,0,0],\"speed_fraction\":0.3} or {\"type\":\"stop\"} or {\"type\":\"wait\",\"duration_ms\":200}.";

#[derive(Debug, Clone)]
pub struct AgentLoopConfig {
    /// OpenAI-compatible base URL (e.g. `http://127.0.0.1:8787/v1`).
    pub llm_endpoint: String,
    pub llm_model: String,
    pub llm_api_key: Option<String>,
    pub loop_hz: f32,
    /// If set, fetch observations from & POST actions to a remote `picker-server` (e.g. `http://picker-pi:8080`).
    pub remote_pi: Option<String>,
    /// Subset of camera names to attach (empty = all available cameras).
    pub camera_names: Vec<String>,
    /// Optional cap on iterations (None = run indefinitely until cancelled).
    pub max_steps: Option<u64>,
    pub system_prompt: String,
    pub request_timeout: Duration,
}

impl AgentLoopConfig {
    pub fn new(llm_endpoint: impl Into<String>, llm_model: impl Into<String>) -> Self {
        Self {
            llm_endpoint: llm_endpoint.into(),
            llm_model: llm_model.into(),
            llm_api_key: None,
            loop_hz: 2.0,
            remote_pi: None,
            camera_names: Vec::new(),
            max_steps: None,
            system_prompt: DEFAULT_SYSTEM_PROMPT.to_string(),
            request_timeout: Duration::from_secs(30),
        }
    }
}

#[derive(Debug, Error)]
pub enum AgentLoopError {
    #[error("HTTP request failed: {0}")]
    Http(#[from] reqwest::Error),
    #[error("OpenAI endpoint returned status {status}: {body}")]
    LlmHttpStatus { status: u16, body: String },
    #[error("failed to parse RobotAction from OpenAI reply '{raw}': {reason}")]
    ParseAction { raw: String, reason: String },
    #[error("remote Pi rejected action with HTTP {status}: {body}")]
    RemotePiStatus { status: u16, body: String },
    #[error("safety supervisor rejected action: {0}")]
    Safety(#[from] SafetyError),
    #[error("actuator execution failed: {0}")]
    Actuator(String),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AgentStepOutcome {
    pub step: u64,
    pub action: RobotAction,
    pub llm_latency_us: u64,
    pub total_latency_us: u64,
    pub estop_blocked: bool,
    pub status_code: u16,
}

#[derive(Debug, Deserialize)]
struct ChatCompletionResponse {
    choices: Vec<ChatChoice>,
}

#[derive(Debug, Deserialize)]
struct ChatChoice {
    message: ChatMessage,
}

#[derive(Debug, Deserialize)]
struct ChatMessage {
    content: Option<String>,
}

/// Returns the JSON Schema for `RobotAction` passed via OpenAI `response_format`.
pub fn robot_action_json_schema() -> Value {
    json!({
        "name": "robot_action",
        "strict": false,
        "schema": {
            "type": "object",
            "required": ["type"],
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ["move_arm", "move_arm_delta", "set_hand", "set_rover", "stop", "wait"]
                },
                "joints_rad": { "type": "array", "items": { "type": "number" } },
                "delta_rad": { "type": "array", "items": { "type": "number" } },
                "speed_fraction": { "type": "number" },
                "throttle_us": { "type": "integer" },
                "steer_us": { "type": "integer" },
                "duration_ms": { "type": "integer" }
            }
        }
    })
}

/// Extracts a `RobotAction` from raw or markdown-fenced OpenAI assistant text.
pub fn parse_action_from_llm_text(raw: &str) -> Result<RobotAction, AgentLoopError> {
    let trimmed = raw.trim();
    if let Ok(act) = serde_json::from_str::<RobotAction>(trimmed) {
        return Ok(act);
    }
    // Strip markdown ```json ... ``` fences or leading/trailing prose around outermost `{...}`.
    if let (Some(start), Some(end)) = (trimmed.find('{'), trimmed.rfind('}')) {
        if end > start {
            let candidate = &trimmed[start..=end];
            if let Ok(act) = serde_json::from_str::<RobotAction>(candidate) {
                return Ok(act);
            }
        }
    }
    Err(AgentLoopError::ParseAction {
        raw: trimmed.chars().take(240).collect(),
        reason: "expected valid RobotAction JSON object".to_string(),
    })
}

/// Executes a single closed-loop observe -> OpenAI chat/completions -> safety-gated act step.
pub async fn run_agent_step(
    client: &reqwest::Client,
    cfg: &AgentLoopConfig,
    local_state: Option<&Arc<AppState>>,
    step: u64,
) -> Result<AgentStepOutcome, AgentLoopError> {
    let step_start_us = monotonic_us();

    // 1. Gather observation JSON + zero-copy latest JPEG frames (local or remote Pi).
    let (obs_json, frames_b64) = if let Some(pi_base) = &cfg.remote_pi {
        fetch_remote_pi_observation(client, pi_base, &cfg.camera_names).await?
    } else if let Some(state) = local_state {
        gather_local_observation(state, &cfg.camera_names)
    } else {
        (json!({"error": "no local state or remote_pi configured"}), Vec::new())
    };

    // 2. Build multimodal OpenAI /v1/chat/completions payload.
    let mut user_content: Vec<Value> = vec![json!({
        "type": "text",
        "text": format!("Current robot telemetry JSON:\n{}", obs_json)
    })];
    for (cam_name, b64) in frames_b64 {
        user_content.push(json!({
            "type": "text",
            "text": format!("Camera frame: {cam_name}")
        }));
        user_content.push(json!({
            "type": "image_url",
            "image_url": {
                "url": format!("data:image/jpeg;base64,{b64}")
            }
        }));
    }

    let payload = json!({
        "model": cfg.llm_model,
        "messages": [
            { "role": "system", "content": cfg.system_prompt },
            { "role": "user", "content": user_content }
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": robot_action_json_schema()
        },
        "temperature": 0.0
    });

    let endpoint = format!(
        "{}/chat/completions",
        cfg.llm_endpoint.trim_end_matches('/')
    );
    let llm_t0 = monotonic_us();
    let mut req = client.post(&endpoint).json(&payload);
    if let Some(key) = &cfg.llm_api_key {
        req = req.bearer_auth(key);
    }
    let resp = req.send().await?;
    let status = resp.status();
    let body_text = resp.text().await?;
    let llm_latency_us = monotonic_us().saturating_sub(llm_t0);

    if !status.is_success() {
        return Err(AgentLoopError::LlmHttpStatus {
            status: status.as_u16(),
            body: body_text,
        });
    }

    let parsed: ChatCompletionResponse =
        serde_json::from_str(&body_text).map_err(|e| AgentLoopError::ParseAction {
            raw: body_text.clone(),
            reason: e.to_string(),
        })?;
    let content = parsed
        .choices
        .first()
        .and_then(|c| c.message.content.as_deref())
        .unwrap_or("");
    let action = parse_action_from_llm_text(content)?;

    // 3. Dispatch through unoverridable SafetySupervisor (locally or via remote Pi POST /action).
    let (estop_blocked, status_code) = if let Some(pi_base) = &cfg.remote_pi {
        let act_url = format!("{}/action", pi_base.trim_end_matches('/'));
        let act_resp = client.post(&act_url).json(&action).send().await?;
        let code = act_resp.status().as_u16();
        if code == 423 {
            warn!(step, "remote Pi returned 423 Locked (E-STOP active)");
            (true, code)
        } else if (200..300).contains(&code) {
            (false, code)
        } else {
            let err_body = act_resp.text().await.unwrap_or_default();
            return Err(AgentLoopError::RemotePiStatus {
                status: code,
                body: err_body,
            });
        }
    } else if let Some(state) = local_state {
        match state.safety.authorize_action(&action) {
            Ok(()) => {
                if action.causes_motion() {
                    state.safety.set_motion_active(true);
                }
                state
                    .actuator
                    .execute_authorized(&action)
                    .map_err(|e| AgentLoopError::Actuator(e.to_string()))?;
                state
                    .action_count
                    .fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                (false, 200)
            }
            Err(SafetyError::EstopLatched(_)) => {
                warn!(step, "local SafetySupervisor blocked LLM action (E-STOP latched)");
                (true, 423)
            }
            Err(e) => return Err(AgentLoopError::Safety(e)),
        }
    } else {
        (false, 200)
    };

    let total_latency_us = monotonic_us().saturating_sub(step_start_us);
    Ok(AgentStepOutcome {
        step,
        action,
        llm_latency_us,
        total_latency_us,
        estop_blocked,
        status_code,
    })
}

/// Runs the continuous OpenAI closed-loop agent controller at `cfg.loop_hz`.
pub async fn run_agent_loop(
    cfg: AgentLoopConfig,
    local_state: Option<Arc<AppState>>,
) -> Result<Vec<AgentStepOutcome>, AgentLoopError> {
    let client = reqwest::Client::builder()
        .timeout(cfg.request_timeout)
        .build()?;
    let period = Duration::from_secs_f32((1.0 / cfg.loop_hz.max(0.05)).min(60.0));
    let mut outcomes = Vec::new();
    let mut step = 0u64;

    loop {
        if let Some(max) = cfg.max_steps {
            if step >= max {
                break;
            }
        }
        step += 1;
        let tick_start = tokio::time::Instant::now();
        match run_agent_step(&client, &cfg, local_state.as_ref(), step).await {
            Ok(outcome) => {
                info!(
                    step = outcome.step,
                    llm_us = outcome.llm_latency_us,
                    total_us = outcome.total_latency_us,
                    estop_blocked = outcome.estop_blocked,
                    status = outcome.status_code,
                    action = ?outcome.action,
                    "agent loop tick complete"
                );
                outcomes.push(outcome);
            }
            Err(err) => {
                warn!(step, error = %err, "agent loop tick failed");
                if cfg.max_steps.is_some() {
                    return Err(err);
                }
            }
        }

        if cfg.max_steps.map(|m| step >= m).unwrap_or(false) {
            break;
        }
        let elapsed = tick_start.elapsed();
        if elapsed < period {
            tokio::time::sleep(period - elapsed).await;
        }
    }
    Ok(outcomes)
}

fn gather_local_observation(
    state: &AppState,
    requested_cams: &[String],
) -> (Value, Vec<(String, String)>) {
    let b64 = base64::engine::general_purpose::STANDARD;
    let cam_names: Vec<String> = if requested_cams.is_empty() {
        state.cameras.names()
    } else {
        requested_cams.to_vec()
    };

    let mut images = Vec::with_capacity(cam_names.len());
    for name in &cam_names {
        if let Some(slot) = state.cameras.get(name) {
            if let Some(frame) = slot.latest() {
                images.push((name.clone(), b64.encode(frame.jpeg.as_slice())));
            }
        }
    }

    let obs = json!({
        "pcb": state.pcb_hub.latest(),
        "arm_hand": state.actuator.state(),
        "safety": state.safety.snapshot(),
    });
    (obs, images)
}

async fn fetch_remote_pi_observation(
    client: &reqwest::Client,
    pi_base: &str,
    requested_cams: &[String],
) -> Result<(Value, Vec<(String, String)>), AgentLoopError> {
    let base = pi_base.trim_end_matches('/');
    let state_resp: StateResponse = client.get(format!("{base}/state")).send().await?.json().await?;
    let cam_names: Vec<String> = if requested_cams.is_empty() {
        state_resp
            .cameras
            .iter()
            .map(|c| c.name.clone())
            .collect()
    } else {
        requested_cams.to_vec()
    };

    let b64 = base64::engine::general_purpose::STANDARD;
    let mut images = Vec::with_capacity(cam_names.len());
    for name in &cam_names {
        let resp = client
            .get(format!("{base}/cameras/{name}/latest.jpg"))
            .send()
            .await?;
        if resp.status().is_success() {
            let bytes = resp.bytes().await?;
            images.push((name.clone(), b64.encode(&bytes)));
        }
    }

    let obs = json!({
        "pcb": state_resp.pcb,
        "arm_hand": state_resp.arm_hand,
        "safety": state_resp.safety,
    });
    Ok((obs, images))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_raw_and_markdown_fenced_robot_action() {
        let raw = r#"{"type":"move_arm_delta","delta_rad":[0.05,0,0,0,0,0],"speed_fraction":0.3}"#;
        let a = parse_action_from_llm_text(raw).unwrap();
        assert!(matches!(a, RobotAction::MoveArmDelta { .. }));

        let fenced = "Here is the next safe move:\n```json\n{\"type\":\"stop\"}\n```";
        let b = parse_action_from_llm_text(fenced).unwrap();
        assert_eq!(b, RobotAction::Stop);
    }
}
