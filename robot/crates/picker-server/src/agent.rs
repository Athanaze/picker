//! Built-in OpenAI-compatible closed-loop vision-language robot controller.
//!
//! Supports BOTH:
//! - **Local / Mission Control mode (`AgentController` in `AppState`)**: grabs zero-copy latest
//!   JPEG frames + compact sensor JSON directly from `AppState`, sends OpenAI
//!   `/v1/chat/completions` with base64 images + JSON action schema, and executes returned
//!   actions through `AppState::dispatch_action` (`SafetySupervisor` + `RobotActuator`) while
//!   exposing live runtime configuration (`POST /agent/config`), single-step ticks
//!   (`POST /agent/step`), and status/history snapshots over `/ws/telemetry`.
//! - **Remote Pi mode (`--remote-pi http://picker-pi:8080`)**: runs on a fast laptop talking
//!   to `picker-server` on the Raspberry Pi over Tailscale!

use std::collections::VecDeque;
use std::sync::{Arc, Mutex, RwLock, Weak};
use std::time::Duration;

use base64::Engine;
use picker_core::{monotonic_us, RobotAction, SafetyError};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use thiserror::Error;
use tokio::sync::watch;
use tracing::{info, warn};

use crate::state::{AppState, LocalActionError, StateResponse};

/// Default local `agy-openai-proxy` OpenAI-compatible base URL.
pub const DEFAULT_LLM_ENDPOINT: &str = "http://127.0.0.1:8787/v1";
/// Default vision-language model name.
pub const DEFAULT_LLM_MODEL: &str = "gemini-4-hydrogen-low";
/// Maximum retained recent step outcomes in `AgentStatus::history`.
const MAX_AGENT_HISTORY: usize = 20;

const DEFAULT_SYSTEM_PROMPT: &str = "You are a real-time robot controller for the Picker SO-101 arm, Amazing Hand, 2-DOF overhead camera boom (pan -90..90 deg, pitch 0..85 deg), and corridor rover. Return ONLY a single valid JSON RobotAction object matching the schema: {\"type\":\"move_arm_delta\",\"delta_rad\":[0,0,0,0,0,0],\"speed_fraction\":0.25} or {\"type\":\"move_arm_ticks\",\"ticks\":[2047,null,null,null,null,null],\"speed\":220,\"torque_limit\":480} or {\"type\":\"go_preset\",\"preset\":\"upright\"} or {\"type\":\"set_hand\",\"joints_rad\":[0,0,0,0,0,0,0,0],\"speed_fraction\":0.3} or {\"type\":\"move_cam_arm\",\"pan_deg\":0,\"pitch_deg\":45,\"speed_deg_s\":40} or {\"type\":\"relax_cam_arm\"} or {\"type\":\"stop\"} or {\"type\":\"wait\",\"duration_ms\":200}.";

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
    #[error("invalid agent configuration: {0}")]
    InvalidConfig(String),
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

/// Live runtime configuration patch accepted by `POST /agent/config`.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct AgentConfigUpdate {
    #[serde(default)]
    pub endpoint: Option<String>,
    #[serde(default)]
    pub model: Option<String>,
    #[serde(default)]
    pub api_key: Option<String>,
    #[serde(default)]
    pub loop_hz: Option<f32>,
    #[serde(default)]
    pub running: Option<bool>,
    #[serde(default)]
    pub max_steps: Option<u64>,
    #[serde(default)]
    pub system_prompt: Option<String>,
}

/// Live serializable LLM agent controller telemetry emitted on `/ws/telemetry`, `/state`,
/// `/agent/config`, and `/agent/step`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AgentStatus {
    pub endpoint: String,
    pub model: String,
    pub loop_hz: f32,
    pub running: bool,
    pub in_flight: bool,
    pub ticks: u64,
    pub last_llm_latency_us: Option<u64>,
    pub last_total_latency_us: Option<u64>,
    pub last_latency_ms: Option<f32>,
    pub last_total_latency_ms: Option<f32>,
    pub last_action: Option<RobotAction>,
    pub last_status_code: Option<u16>,
    pub last_estop_blocked: bool,
    pub estop_blocked_count: u64,
    pub last_error: Option<String>,
    pub history: Vec<AgentStepOutcome>,
}

/// Response returned by `POST /agent/step`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AgentStepResponse {
    pub ok: bool,
    pub outcome: AgentStepOutcome,
    pub status: AgentStatus,
}

struct AgentControllerInner {
    cfg: AgentLoopConfig,
    running: bool,
    in_flight: bool,
    ticks: u64,
    last_llm_latency_us: Option<u64>,
    last_total_latency_us: Option<u64>,
    last_action: Option<RobotAction>,
    last_status_code: Option<u16>,
    last_estop_blocked: bool,
    estop_blocked_count: u64,
    last_error: Option<String>,
    history: VecDeque<AgentStepOutcome>,
}

impl AgentControllerInner {
    fn new(cfg: AgentLoopConfig) -> Self {
        Self {
            cfg,
            running: false,
            in_flight: false,
            ticks: 0,
            last_llm_latency_us: None,
            last_total_latency_us: None,
            last_action: None,
            last_status_code: None,
            last_estop_blocked: false,
            estop_blocked_count: 0,
            last_error: None,
            history: VecDeque::with_capacity(MAX_AGENT_HISTORY),
        }
    }

    fn snapshot(&self) -> AgentStatus {
        AgentStatus {
            endpoint: self.cfg.llm_endpoint.clone(),
            model: self.cfg.llm_model.clone(),
            loop_hz: self.cfg.loop_hz,
            running: self.running,
            in_flight: self.in_flight,
            ticks: self.ticks,
            last_llm_latency_us: self.last_llm_latency_us,
            last_total_latency_us: self.last_total_latency_us,
            last_latency_ms: self.last_llm_latency_us.map(|us| us as f32 / 1000.0),
            last_total_latency_ms: self.last_total_latency_us.map(|us| us as f32 / 1000.0),
            last_action: self.last_action.clone(),
            last_status_code: self.last_status_code,
            last_estop_blocked: self.last_estop_blocked,
            estop_blocked_count: self.estop_blocked_count,
            last_error: self.last_error.clone(),
            history: self.history.iter().cloned().collect(),
        }
    }
}

/// Shared OpenAI / `agy-openai-proxy` controller held inside `AppState`.
///
/// Reuses the exact same `reqwest::Client`, prompt, schema, multimodal observation builder,
/// and `AppState::dispatch_action` safety gate for both `POST /agent/step` and the optional
/// background closed-loop task toggled by `POST /agent/config`.
pub struct AgentController {
    client: reqwest::Client,
    inner: RwLock<AgentControllerInner>,
    step_lock: tokio::sync::Mutex<()>,
    cancel_tx: Mutex<Option<watch::Sender<bool>>>,
}

impl AgentController {
    /// Creates an idle `AgentController` pre-populated with local `agy-openai-proxy` defaults.
    pub fn new_default() -> Arc<Self> {
        let mut cfg = AgentLoopConfig::new(DEFAULT_LLM_ENDPOINT, DEFAULT_LLM_MODEL);
        cfg.loop_hz = 1.0;
        Self::new(cfg)
    }

    /// Creates an idle `AgentController` with the supplied initial configuration.
    pub fn new(cfg: AgentLoopConfig) -> Arc<Self> {
        let client = reqwest::Client::builder()
            .timeout(cfg.request_timeout)
            .build()
            .unwrap_or_else(|_| reqwest::Client::new());
        Arc::new(Self {
            client,
            inner: RwLock::new(AgentControllerInner::new(cfg)),
            step_lock: tokio::sync::Mutex::new(()),
            cancel_tx: Mutex::new(None),
        })
    }

    /// Returns a non-blocking snapshot of current LLM agent configuration, stats, and history.
    pub fn status(&self) -> AgentStatus {
        self.inner
            .read()
            .expect("agent inner read")
            .snapshot()
    }

    /// Applies initial CLI config without starting the background loop (e.g. before `tokio::spawn`).
    pub fn set_initial_config(
        &self,
        endpoint: Option<String>,
        model: String,
        api_key: Option<String>,
        loop_hz: f32,
        max_steps: Option<u64>,
    ) {
        if let Ok(mut guard) = self.inner.write() {
            if let Some(ep) = endpoint {
                let trimmed = ep.trim();
                if !trimmed.is_empty() {
                    guard.cfg.llm_endpoint = trimmed.to_string();
                }
            }
            if !model.trim().is_empty() {
                guard.cfg.llm_model = model.trim().to_string();
            }
            guard.cfg.llm_api_key = api_key;
            if loop_hz.is_finite() && loop_hz > 0.0 {
                guard.cfg.loop_hz = loop_hz.clamp(0.05, 20.0);
            }
            guard.cfg.max_steps = max_steps;
        }
    }

    /// Updates live agent configuration (`endpoint`, `model`, `loop_hz`, `running`) and
    /// spawns or stops the background closed-loop task when `running` toggles.
    pub fn configure(
        self: &Arc<Self>,
        state: &Arc<AppState>,
        update: AgentConfigUpdate,
    ) -> Result<AgentStatus, AgentLoopError> {
        if let Some(hz) = update.loop_hz {
            if !hz.is_finite() || hz <= 0.0 {
                return Err(AgentLoopError::InvalidConfig(format!(
                    "loop_hz must be finite and > 0 (got {hz})"
                )));
            }
        }

        let should_run: bool;
        let status: AgentStatus;
        {
            let mut guard = self.inner.write().expect("agent inner write");
            if let Some(ep) = update.endpoint {
                let trimmed = ep.trim().to_string();
                if trimmed.is_empty() {
                    return Err(AgentLoopError::InvalidConfig(
                        "endpoint must not be empty".to_string(),
                    ));
                }
                guard.cfg.llm_endpoint = trimmed;
            }
            if let Some(model) = update.model {
                let trimmed = model.trim().to_string();
                if trimmed.is_empty() {
                    return Err(AgentLoopError::InvalidConfig(
                        "model must not be empty".to_string(),
                    ));
                }
                guard.cfg.llm_model = trimmed;
            }
            if let Some(api_key) = update.api_key {
                guard.cfg.llm_api_key = if api_key.trim().is_empty() {
                    None
                } else {
                    Some(api_key)
                };
            }
            if let Some(hz) = update.loop_hz {
                guard.cfg.loop_hz = hz.clamp(0.05, 20.0);
            }
            if let Some(max_steps) = update.max_steps {
                guard.cfg.max_steps = Some(max_steps);
            }
            if let Some(prompt) = update.system_prompt {
                if !prompt.trim().is_empty() {
                    guard.cfg.system_prompt = prompt;
                }
            }
            if let Some(run_flag) = update.running {
                if run_flag && guard.cfg.llm_endpoint.trim().is_empty() {
                    return Err(AgentLoopError::InvalidConfig(
                        "cannot start agent loop without an LLM endpoint".to_string(),
                    ));
                }
                guard.running = run_flag;
                if run_flag {
                    guard.last_error = None;
                }
            }
            should_run = guard.running;
            status = guard.snapshot();
        }

        if should_run {
            self.ensure_background_loop_running(Arc::downgrade(state));
        } else {
            self.stop_background_loop();
        }

        Ok(status)
    }

    /// Executes ONE live OpenAI/`agy-openai-proxy` tick against current `CameraRegistry` frames +
    /// `PcbTelemetryHub` + `ArmHandState`, routes the returned `RobotAction` through
    /// `AppState::dispatch_action`, and updates `AgentStatus` + `history`.
    pub async fn step_once(
        self: &Arc<Self>,
        state: Arc<AppState>,
    ) -> Result<AgentStepResponse, AgentLoopError> {
        let _guard = self.step_lock.lock().await;

        let (cfg, next_step) = {
            let mut inner = self.inner.write().expect("agent inner write");
            if inner.cfg.llm_endpoint.trim().is_empty() {
                return Err(AgentLoopError::InvalidConfig(
                    "LLM endpoint is empty".to_string(),
                ));
            }
            inner.in_flight = true;
            (inner.cfg.clone(), inner.ticks + 1)
        };

        let result = run_agent_step(&self.client, &cfg, Some(&state), next_step).await;

        let mut inner = self.inner.write().expect("agent inner write");
        inner.in_flight = false;

        match result {
            Ok(outcome) => {
                inner.ticks = outcome.step;
                inner.last_llm_latency_us = Some(outcome.llm_latency_us);
                inner.last_total_latency_us = Some(outcome.total_latency_us);
                inner.last_action = Some(outcome.action.clone());
                inner.last_status_code = Some(outcome.status_code);
                inner.last_estop_blocked = outcome.estop_blocked;
                if outcome.estop_blocked {
                    inner.estop_blocked_count = inner.estop_blocked_count.saturating_add(1);
                }
                inner.last_error = None;
                if inner.history.len() >= MAX_AGENT_HISTORY {
                    inner.history.pop_front();
                }
                inner.history.push_back(outcome.clone());

                let status = inner.snapshot();
                Ok(AgentStepResponse {
                    ok: true,
                    outcome,
                    status,
                })
            }
            Err(err) => {
                if let AgentLoopError::LlmHttpStatus { status, .. } = &err {
                    inner.last_status_code = Some(*status);
                }
                inner.last_error = Some(err.to_string());
                Err(err)
            }
        }
    }

    fn ensure_background_loop_running(self: &Arc<Self>, weak_state: Weak<AppState>) {
        let mut cancel_slot = self.cancel_tx.lock().expect("agent cancel_tx lock");
        if cancel_slot.is_some() {
            return;
        }
        let (tx, mut rx) = watch::channel(false);
        *cancel_slot = Some(tx);
        drop(cancel_slot);

        let controller = Arc::clone(self);
        tokio::spawn(async move {
            let mut local_iters = 0u64;
            info!("Mission Control background LLM agent loop started");
            loop {
                if *rx.borrow() {
                    break;
                }
                let Some(state) = weak_state.upgrade() else {
                    break;
                };
                let (running, loop_hz, max_steps) = {
                    let g = controller.inner.read().expect("agent inner read");
                    (g.running, g.cfg.loop_hz, g.cfg.max_steps)
                };
                if !running {
                    break;
                }
                if let Some(max) = max_steps {
                    if local_iters >= max {
                        if let Ok(mut g) = controller.inner.write() {
                            g.running = false;
                        }
                        break;
                    }
                }

                let tick_start = tokio::time::Instant::now();
                local_iters += 1;
                match controller.step_once(state).await {
                    Ok(resp) => {
                        info!(
                            step = resp.outcome.step,
                            llm_us = resp.outcome.llm_latency_us,
                            total_us = resp.outcome.total_latency_us,
                            estop_blocked = resp.outcome.estop_blocked,
                            status = resp.outcome.status_code,
                            action = ?resp.outcome.action,
                            "agent controller tick complete"
                        );
                    }
                    Err(err) => {
                        warn!(error = %err, "agent controller tick failed");
                    }
                }

                if let Some(max) = max_steps {
                    if local_iters >= max {
                        if let Ok(mut g) = controller.inner.write() {
                            g.running = false;
                        }
                        break;
                    }
                }

                let period = Duration::from_secs_f32((1.0 / loop_hz.max(0.05)).min(60.0));
                let elapsed = tick_start.elapsed();
                if elapsed < period {
                    tokio::select! {
                        _ = tokio::time::sleep(period - elapsed) => {}
                        _ = rx.changed() => {
                            if *rx.borrow() {
                                break;
                            }
                        }
                    }
                }
            }

            if let Ok(mut slot) = controller.cancel_tx.lock() {
                slot.take();
            }
            info!("Mission Control background LLM agent loop stopped");
        });
    }

    fn stop_background_loop(&self) {
        if let Ok(mut slot) = self.cancel_tx.lock() {
            if let Some(tx) = slot.take() {
                let _ = tx.send(true);
            }
        }
    }
}

impl Drop for AgentController {
    fn drop(&mut self) {
        self.stop_background_loop();
    }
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
                    "enum": [
                        "move_arm",
                        "move_arm_delta",
                        "move_arm_ticks",
                        "set_arm_torque",
                        "go_preset",
                        "set_hand",
                        "set_rover",
                        "move_cam_arm",
                        "relax_cam_arm",
                        "stop",
                        "wait"
                    ]
                },
                "joints_rad": { "type": "array", "items": { "type": "number" } },
                "delta_rad": { "type": "array", "items": { "type": "number" } },
                "ticks": { "type": "array", "items": { "type": ["integer", "null"] } },
                "speed": { "type": "integer" },
                "torque_limit": { "type": "integer" },
                "enabled": { "type": "boolean" },
                "preset": { "type": "string", "enum": ["upright", "rest"] },
                "speed_fraction": { "type": "number" },
                "throttle_us": { "type": "integer" },
                "steer_us": { "type": "integer" },
                "pan_deg": { "type": "number" },
                "pitch_deg": { "type": "number" },
                "speed_deg_s": { "type": "number" },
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

    // 1. Gather observation JSON + oriented latest JPEG frames (local or remote Pi).
    let (obs_json, frames_b64) = if let Some(pi_base) = &cfg.remote_pi {
        fetch_remote_pi_observation(client, pi_base, &cfg.camera_names).await?
    } else if let Some(state) = local_state {
        gather_local_observation(state, &cfg.camera_names).await
    } else {
        (json!({"error": "no local state or remote_pi configured"}), Vec::new())
    };

    // 2. Build multimodal OpenAI /v1/chat/completions payload.
    let mut user_content: Vec<Value> = vec![json!({
        "type": "text",
        "text": format!("Current robot telemetry JSON:\n{}", obs_json)
    })];
    for frame in frames_b64 {
        user_content.push(json!({
            "type": "text",
            "text": format!(
                "Camera frame: {} ({}x{}, rotation_deg={})",
                frame.name, frame.width, frame.height, frame.rotation_deg
            )
        }));
        user_content.push(json!({
            "type": "image_url",
            "image_url": {
                "url": format!("data:image/jpeg;base64,{}", frame.jpeg_b64)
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
        match state.dispatch_action(&action) {
            Ok(_) => (false, 200),
            Err(LocalActionError::Safety(SafetyError::EstopLatched(_))) => {
                warn!(step, "local SafetySupervisor blocked LLM action (E-STOP latched)");
                (true, 423)
            }
            Err(LocalActionError::Safety(e)) => return Err(AgentLoopError::Safety(e)),
            Err(LocalActionError::CamArmUnavailable(e)) => return Err(AgentLoopError::Actuator(e)),
            Err(LocalActionError::Actuator(e)) => return Err(AgentLoopError::Actuator(e)),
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

struct AgentCameraFrame {
    name: String,
    jpeg_b64: String,
    width: u16,
    height: u16,
    rotation_deg: u16,
}

async fn gather_local_observation(
    state: &AppState,
    requested_cams: &[String],
) -> (Value, Vec<AgentCameraFrame>) {
    let b64 = base64::engine::general_purpose::STANDARD;
    let cam_names: Vec<String> = if requested_cams.is_empty() {
        state.cameras.names()
    } else {
        requested_cams.to_vec()
    };

    let mut images = Vec::with_capacity(cam_names.len());
    let mut cam_meta = Vec::with_capacity(cam_names.len());
    for name in &cam_names {
        if let Some(slot) = state.cameras.get(name) {
            let stats = slot.stats();
            match slot.latest_oriented_jpeg_async().await {
                Some(Ok(oriented)) => {
                    cam_meta.push(json!({
                        "name": name,
                        "transport": stats.transport,
                        "connected": stats.connected,
                        "width": oriented.width,
                        "height": oriented.height,
                        "rotation_deg": oriented.rotation_deg,
                    }));
                    images.push(AgentCameraFrame {
                        name: name.clone(),
                        jpeg_b64: b64.encode(oriented.jpeg.as_ref()),
                        width: oriented.width,
                        height: oriented.height,
                        rotation_deg: oriented.rotation_deg,
                    });
                }
                Some(Err(err)) => {
                    warn!(camera = %name, error = %err, "failed to orient camera frame for LLM; falling back to raw JPEG");
                    if let Some(frame) = slot.latest() {
                        let w = frame.width.min(u32::from(u16::MAX)) as u16;
                        let h = frame.height.min(u32::from(u16::MAX)) as u16;
                        cam_meta.push(json!({
                            "name": name,
                            "transport": stats.transport,
                            "connected": stats.connected,
                            "width": w,
                            "height": h,
                            "rotation_deg": 0,
                        }));
                        images.push(AgentCameraFrame {
                            name: name.clone(),
                            jpeg_b64: b64.encode(frame.jpeg.as_slice()),
                            width: w,
                            height: h,
                            rotation_deg: 0,
                        });
                    }
                }
                None => {}
            }
        }
    }

    let obs = json!({
        "pcb": state.pcb_hub.latest(),
        "arm_hand": state.actuator.latest_arm_state(),
        "cam_arm": state.cam_arm.status(),
        "safety": state.safety.snapshot(),
        "cameras": cam_meta,
    });
    (obs, images)
}

async fn fetch_remote_pi_observation(
    client: &reqwest::Client,
    pi_base: &str,
    requested_cams: &[String],
) -> Result<(Value, Vec<AgentCameraFrame>), AgentLoopError> {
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
    let mut cam_meta = Vec::with_capacity(cam_names.len());
    for name in &cam_names {
        let stats = state_resp.cameras.iter().find(|c| &c.name == name);
        let resp = client
            .get(format!("{base}/cameras/{name}/snapshot.jpg"))
            .send()
            .await?;
        if resp.status().is_success() {
            let hdr_w = resp
                .headers()
                .get("x-image-width")
                .and_then(|v| v.to_str().ok())
                .and_then(|s| s.parse::<u16>().ok());
            let hdr_h = resp
                .headers()
                .get("x-image-height")
                .and_then(|v| v.to_str().ok())
                .and_then(|s| s.parse::<u16>().ok());
            let hdr_rot = resp
                .headers()
                .get("x-rotation-deg")
                .and_then(|v| v.to_str().ok())
                .and_then(|s| s.parse::<u16>().ok());
            let rotation_deg = hdr_rot.or_else(|| stats.map(|s| s.rotation_deg)).unwrap_or(0);
            let swapped = rotation_deg == 90 || rotation_deg == 270;
            let width = hdr_w
                .or_else(|| stats.map(|s| if swapped { s.height } else { s.width }))
                .unwrap_or(0);
            let height = hdr_h
                .or_else(|| stats.map(|s| if swapped { s.width } else { s.height }))
                .unwrap_or(0);
            let bytes = resp.bytes().await?;
            cam_meta.push(json!({
                "name": name,
                "transport": stats.map(|s| s.transport.as_ref()).unwrap_or("unknown"),
                "connected": stats.map(|s| s.connected).unwrap_or(true),
                "width": width,
                "height": height,
                "rotation_deg": rotation_deg,
            }));
            images.push(AgentCameraFrame {
                name: name.clone(),
                jpeg_b64: b64.encode(&bytes),
                width,
                height,
                rotation_deg,
            });
        }
    }

    let obs = json!({
        "pcb": state_resp.pcb,
        "arm_hand": state_resp.arm_hand,
        "cam_arm": state_resp.cam_arm,
        "safety": state_resp.safety,
        "cameras": cam_meta,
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

        let ticks = r#"{"type":"move_arm_ticks","ticks":[2048,null,null,null,null,null],"speed":220,"torque_limit":480}"#;
        let c = parse_action_from_llm_text(ticks).unwrap();
        assert!(matches!(c, RobotAction::MoveArmTicks { .. }));

        let cam_mv = r#"{"type":"move_cam_arm","pan_deg":15,"pitch_deg":60,"speed_deg_s":35}"#;
        let d = parse_action_from_llm_text(cam_mv).unwrap();
        assert_eq!(
            d,
            RobotAction::MoveCamArm {
                pan_deg: 15.0,
                pitch_deg: 60.0,
                speed_deg_s: Some(35.0),
            }
        );

        let cam_rel = r#"{"type":"relax_cam_arm"}"#;
        let e = parse_action_from_llm_text(cam_rel).unwrap();
        assert_eq!(e, RobotAction::RelaxCamArm);
    }
}
