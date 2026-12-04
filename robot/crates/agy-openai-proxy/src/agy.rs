use std::collections::{HashSet, VecDeque};
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde::Deserialize;
use serde_json::{json, Value};
use thiserror::Error;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::{Child, ChildStdin, ChildStdout, Command};
use tokio::sync::{mpsc, Mutex, RwLock};
use tracing::{debug, info, trace, warn};

use crate::config::{Effort, ProxyConfig, ProxyMode};
use crate::openai::{ModelObject, Usage};

const STDERR_TAIL_LINES: usize = 64;
const STREAM_ISOLATION_PREFIX: &str =
    "[New independent request: ignore earlier turns unless explicitly referenced below.]\n\n";

#[derive(Debug, Error)]
pub enum AgyError {
    #[error("agy rejected request: {0}")]
    CliRejected(String),
    #[error("agy turn failed (status={status}): {message}")]
    TurnFailed { status: String, message: String },
    #[error("agy request timed out after {timeout_secs}s")]
    Timeout { timeout_secs: u64 },
    #[error("agy stream-json mode is unsupported by binary: {0}")]
    StreamJsonUnsupported(String),
    #[error("failed to spawn `{bin}`: {source}")]
    SpawnIo {
        bin: String,
        #[source]
        source: std::io::Error,
    },
    #[error("agy process exited prematurely: {stderr}")]
    ProcessDied {
        emitted_any_delta: bool,
        stderr: String,
    },
    #[error("I/O error communicating with agy process: {message}")]
    Io {
        emitted_any_delta: bool,
        message: String,
    },
    #[error("failed to parse agy JSON output: {message}")]
    ProtocolError { message: String },
    #[error("streaming client disconnected mid-turn")]
    ClientDisconnected,
}

impl AgyError {
    pub fn is_invalid_model(&self) -> bool {
        match self {
            AgyError::CliRejected(m) | AgyError::TurnFailed { message: m, .. } => {
                let lower = m.to_ascii_lowercase();
                lower.contains("invalid model") || lower.contains("not recognized as a known model")
            }
            _ => false,
        }
    }

    pub fn is_retryable_stale_worker(&self) -> bool {
        matches!(
            self,
            AgyError::ProcessDied {
                emitted_any_delta: false,
                ..
            } | AgyError::Io {
                emitted_any_delta: false,
                ..
            }
        )
    }
}

/// Unique key pinning a persistent `agy` worker's startup flags.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct WorkerKey {
    pub model: String,
    pub effort: Effort,
    pub json_schema: Option<String>,
    pub sandbox: bool,
}

/// Result returned by a single `agy` turn (persistent or oneshot).
#[derive(Debug, Clone)]
pub struct TurnOutput {
    pub response_text: String,
    pub structured_output: Option<Value>,
    pub usage: Usage,
    pub conversation_id: Option<String>,
    pub agy_turn_ms: u64,
    pub spawn_ms: u64,
    pub session_reused: bool,
    pub mode_used: &'static str,
    pub emitted_any_delta: bool,
}

/// Build the session-only `--settings` JSON enforcing strictly read-only camera-frame access.
pub fn build_readonly_settings(image_root: &Path) -> String {
    let root_str = image_root.to_string_lossy();
    json!({
        "permissions": {
            "deny": [
                "command(*)",
                "write_file(*)",
                "read_url(*)",
                "execute_url(*)",
                "download_url(*)",
                "mcp(*)"
            ],
            "allow": [
                format!("read_file({root_str})")
            ]
        }
    })
    .to_string()
}

// ---------------------------------------------------------------------------
// NDJSON / JSON deserialization types matching `agy --output-format json|stream-json`
// ---------------------------------------------------------------------------

#[derive(Debug, Deserialize)]
struct StreamEnvelope {
    event: String,
    #[serde(default)]
    conversation_id: Option<String>,
    #[serde(default)]
    step_update: Option<StepUpdatePayload>,
    #[serde(default)]
    result: Option<AgyResultPayload>,
}

#[derive(Debug, Deserialize)]
struct StepUpdatePayload {
    #[serde(default)]
    step_type: String,
    #[serde(default)]
    text_delta: Option<String>,
}

#[derive(Debug, Deserialize)]
struct AgyResultPayload {
    #[serde(default)]
    conversation_id: Option<String>,
    #[serde(default)]
    status: String,
    #[serde(default)]
    response: String,
    #[serde(default)]
    error: Option<String>,
    #[serde(default)]
    structured_output: Option<Value>,
    #[serde(default)]
    usage: Option<AgyUsage>,
}

#[derive(Debug, Default, Deserialize)]
struct AgyUsage {
    #[serde(default)]
    input_tokens: u64,
    #[serde(default)]
    output_tokens: u64,
    #[serde(default)]
    total_tokens: u64,
}

// ---------------------------------------------------------------------------
// Persistent `stream-json` worker
// ---------------------------------------------------------------------------

struct PersistentWorker {
    key: WorkerKey,
    child: Child,
    stdin: ChildStdin,
    stdout: BufReader<ChildStdout>,
    stderr_tail: Arc<Mutex<VecDeque<String>>>,
    conversation_id: Option<String>,
    turns_completed: u64,
    cum_input_tokens: u64,
    cum_output_tokens: u64,
    cum_total_tokens: u64,
    last_used: Instant,
}

impl PersistentWorker {
    async fn spawn(
        agy_bin: &str,
        image_root: &Path,
        key: WorkerKey,
        timeout: Duration,
    ) -> Result<(Self, u64), AgyError> {
        let t_spawn = Instant::now();
        let mut cmd = Command::new(agy_bin);
        cmd.arg("--input-format")
            .arg("stream-json")
            .arg("--output-format")
            .arg("stream-json")
            .arg("--disable-slash-commands")
            .arg("--effort")
            .arg(key.effort.as_str())
            .arg("--model")
            .arg(&key.model)
            .arg("--add-dir")
            .arg(image_root);

        if key.sandbox {
            cmd.arg("--sandbox")
                .arg("--settings")
                .arg(build_readonly_settings(image_root));
        }

        if let Some(schema) = &key.json_schema {
            cmd.arg("--json-schema").arg(schema);
        }

        cmd.current_dir(image_root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .kill_on_drop(true);

        let mut child = cmd.spawn().map_err(|source| AgyError::SpawnIo {
            bin: agy_bin.to_string(),
            source,
        })?;

        let stdin = child.stdin.take().ok_or_else(|| AgyError::ProtocolError {
            message: "failed to capture agy stdin pipe".to_string(),
        })?;
        let stdout = child.stdout.take().ok_or_else(|| AgyError::ProtocolError {
            message: "failed to capture agy stdout pipe".to_string(),
        })?;
        let stderr = child.stderr.take().ok_or_else(|| AgyError::ProtocolError {
            message: "failed to capture agy stderr pipe".to_string(),
        })?;

        let stderr_tail = spawn_stderr_drainer(stderr);
        let mut reader = BufReader::new(stdout);
        let mut line = String::new();

        // Wait for `init` event (or immediate CLI error envelope).
        let init_res = tokio::time::timeout(timeout, async {
            loop {
                line.clear();
                let n = reader.read_line(&mut line).await.map_err(|e| AgyError::Io {
                    emitted_any_delta: false,
                    message: e.to_string(),
                })?;
                if n == 0 {
                    // Process exited before `init`.
                    let _ = tokio::time::timeout(Duration::from_millis(250), child.wait()).await;
                    let err_txt = collect_stderr(&stderr_tail).await;
                    if looks_like_stream_json_unsupported(&err_txt) {
                        return Err(AgyError::StreamJsonUnsupported(err_txt));
                    }
                    return Err(AgyError::ProcessDied {
                        emitted_any_delta: false,
                        stderr: err_txt,
                    });
                }

                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }

                match serde_json::from_str::<StreamEnvelope>(trimmed) {
                    Ok(env) if env.event == "init" => {
                        return Ok(env.conversation_id);
                    }
                    Ok(env) if env.event == "result" => {
                        let msg = env
                            .result
                            .and_then(|r| r.error.or(Some(r.response)))
                            .unwrap_or_else(|| "agy terminated during init".to_string());
                        return Err(AgyError::CliRejected(msg));
                    }
                    Ok(other) => {
                        trace!(event = %other.event, "ignoring unexpected pre-init event");
                    }
                    Err(_) => {
                        // Also check plain JSON error envelope (`--output-format json`-style).
                        if let Ok(res) = serde_json::from_str::<AgyResultPayload>(trimmed) {
                            if res.status != "SUCCESS" {
                                let msg = res
                                    .error
                                    .filter(|s| !s.is_empty())
                                    .unwrap_or(res.response);
                                return Err(AgyError::CliRejected(msg));
                            }
                        }
                        trace!(line = %trimmed, "ignoring non-JSON pre-init stdout line");
                    }
                }
            }
        })
        .await;

        let conversation_id = match init_res {
            Ok(Ok(cid)) => cid,
            Ok(Err(err)) => return Err(err),
            Err(_) => {
                return Err(AgyError::Timeout {
                    timeout_secs: timeout.as_secs(),
                });
            }
        };

        let spawn_ms = t_spawn.elapsed().as_millis() as u64;
        debug!(
            model = %key.model,
            effort = %key.effort.as_str(),
            has_schema = key.json_schema.is_some(),
            spawn_ms,
            "spawned warm persistent agy worker"
        );

        Ok((
            Self {
                key,
                child,
                stdin,
                stdout: reader,
                stderr_tail,
                conversation_id,
                turns_completed: 0,
                cum_input_tokens: 0,
                cum_output_tokens: 0,
                cum_total_tokens: 0,
                last_used: Instant::now(),
            },
            spawn_ms,
        ))
    }

    fn is_alive(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    async fn run_turn(
        &mut self,
        prompt: &str,
        timeout: Duration,
        stream_tx: Option<&mpsc::UnboundedSender<String>>,
        spawn_ms: u64,
        session_reused: bool,
    ) -> Result<TurnOutput, AgyError> {
        let t_turn = Instant::now();
        let effective_prompt = if self.turns_completed > 0 {
            let mut s = String::with_capacity(STREAM_ISOLATION_PREFIX.len() + prompt.len());
            s.push_str(STREAM_ISOLATION_PREFIX);
            s.push_str(prompt);
            s
        } else {
            prompt.to_string()
        };

        let mut payload = serde_json::to_string(&json!({
            "event": "user",
            "message": { "content": effective_prompt }
        }))
        .map_err(|e| AgyError::ProtocolError {
            message: e.to_string(),
        })?;
        payload.push('\n');

        self.stdin
            .write_all(payload.as_bytes())
            .await
            .map_err(|e| AgyError::Io {
                emitted_any_delta: false,
                message: format!("stdin write failed: {e}"),
            })?;
        self.stdin.flush().await.map_err(|e| AgyError::Io {
            emitted_any_delta: false,
            message: format!("stdin flush failed: {e}"),
        })?;

        let mut emitted_any_delta = false;
        let mut line = String::new();

        let turn_res = tokio::time::timeout(timeout, async {
            loop {
                line.clear();
                let n = self
                    .stdout
                    .read_line(&mut line)
                    .await
                    .map_err(|e| AgyError::Io {
                        emitted_any_delta,
                        message: format!("stdout read failed: {e}"),
                    })?;
                if n == 0 {
                    let _ = tokio::time::timeout(Duration::from_millis(200), self.child.wait()).await;
                    let stderr = collect_stderr(&self.stderr_tail).await;
                    return Err(AgyError::ProcessDied {
                        emitted_any_delta,
                        stderr,
                    });
                }

                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }

                let env: StreamEnvelope = match serde_json::from_str(trimmed) {
                    Ok(e) => e,
                    Err(err) => {
                        trace!(line = %trimmed, error = %err, "ignoring non-JSON stream-json line");
                        continue;
                    }
                };

                match env.event.as_str() {
                    "step_update" => {
                        if let Some(su) = env.step_update {
                            if su.step_type == "agent_response" {
                                if let Some(delta) = su.text_delta {
                                    if !delta.is_empty() {
                                        if let Some(tx) = stream_tx {
                                            if tx.send(delta).is_err() {
                                                return Err(AgyError::ClientDisconnected);
                                            }
                                            emitted_any_delta = true;
                                        }
                                    }
                                }
                            }
                        }
                    }
                    "result" => {
                        let res = env.result.ok_or_else(|| AgyError::ProtocolError {
                            message: "result event missing result payload".to_string(),
                        })?;

                        if !res.status.eq_ignore_ascii_case("SUCCESS") {
                            let message = res
                                .error
                                .filter(|s| !s.is_empty())
                                .unwrap_or_else(|| format!("agy returned status {}", res.status));
                            return Err(AgyError::TurnFailed {
                                status: res.status,
                                message,
                            });
                        }

                        let usage = match res.usage {
                            Some(u) => {
                                let prompt_tokens =
                                    u.input_tokens.saturating_sub(self.cum_input_tokens);
                                let completion_tokens =
                                    u.output_tokens.saturating_sub(self.cum_output_tokens);
                                let total_tokens = u
                                    .total_tokens
                                    .saturating_sub(self.cum_total_tokens)
                                    .max(prompt_tokens.saturating_add(completion_tokens));
                                self.cum_input_tokens = u.input_tokens;
                                self.cum_output_tokens = u.output_tokens;
                                self.cum_total_tokens = u.total_tokens;
                                Usage {
                                    prompt_tokens,
                                    completion_tokens,
                                    total_tokens,
                                }
                            }
                            None => Usage::default(),
                        };

                        if let Some(cid) = res.conversation_id.or(env.conversation_id) {
                            self.conversation_id = Some(cid);
                        }
                        self.turns_completed += 1;
                        self.last_used = Instant::now();

                        return Ok(TurnOutput {
                            response_text: res.response,
                            structured_output: res.structured_output,
                            usage,
                            conversation_id: self.conversation_id.clone(),
                            agy_turn_ms: t_turn.elapsed().as_millis() as u64,
                            spawn_ms,
                            session_reused,
                            mode_used: "persistent",
                            emitted_any_delta,
                        });
                    }
                    _ => {}
                }
            }
        })
        .await;

        match turn_res {
            Ok(inner) => inner,
            Err(_) => Err(AgyError::Timeout {
                timeout_secs: timeout.as_secs(),
            }),
        }
    }
}

// ---------------------------------------------------------------------------
// Oneshot `--print` execution (both `json` and `stream-json` output formats)
// ---------------------------------------------------------------------------

async fn run_oneshot(
    agy_bin: &str,
    image_root: &Path,
    extra_dir: Option<&Path>,
    key: &WorkerKey,
    prompt: &str,
    timeout: Duration,
    stream_tx: Option<&mpsc::UnboundedSender<String>>,
) -> Result<TurnOutput, AgyError> {
    let t_start = Instant::now();
    let streaming = stream_tx.is_some();

    let mut cmd = Command::new(agy_bin);
    cmd.arg("--output-format")
        .arg(if streaming { "stream-json" } else { "json" })
        .arg("--disable-slash-commands")
        .arg("--effort")
        .arg(key.effort.as_str())
        .arg("--model")
        .arg(&key.model)
        .arg("--print-timeout")
        .arg(format!("{}s", timeout.as_secs().max(1)))
        .arg("--add-dir")
        .arg(image_root);

    if let Some(dir) = extra_dir {
        if dir != image_root {
            cmd.arg("--add-dir").arg(dir);
        }
    }

    if key.sandbox {
        cmd.arg("--sandbox")
            .arg("--settings")
            .arg(build_readonly_settings(image_root));
    }

    if let Some(schema) = &key.json_schema {
        cmd.arg("--json-schema").arg(schema);
    }

    // Attach prompt with `--print=<prompt>` so leading dashes or subsequent flags
    // are never misparsed by Go's flag package.
    cmd.arg(format!("--print={prompt}"));

    cmd.current_dir(image_root)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true);

    let mut child = cmd.spawn().map_err(|source| AgyError::SpawnIo {
        bin: agy_bin.to_string(),
        source,
    })?;

    let stdout = child.stdout.take().ok_or_else(|| AgyError::ProtocolError {
        message: "failed to capture agy stdout pipe".to_string(),
    })?;
    let stderr = child.stderr.take().ok_or_else(|| AgyError::ProtocolError {
        message: "failed to capture agy stderr pipe".to_string(),
    })?;
    let stderr_tail = spawn_stderr_drainer(stderr);
    let mut reader = BufReader::new(stdout);

    if streaming {
        let mut emitted_any_delta = false;
        let mut line = String::new();
        let res = tokio::time::timeout(timeout, async {
            let mut final_result: Option<AgyResultPayload> = None;
            loop {
                line.clear();
                let n = reader.read_line(&mut line).await.map_err(|e| AgyError::Io {
                    emitted_any_delta,
                    message: e.to_string(),
                })?;
                if n == 0 {
                    break;
                }
                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }
                if let Ok(env) = serde_json::from_str::<StreamEnvelope>(trimmed) {
                    match env.event.as_str() {
                        "step_update" => {
                            if let Some(su) = env.step_update {
                                if su.step_type == "agent_response" {
                                    if let Some(delta) = su.text_delta {
                                        if !delta.is_empty() {
                                            if let Some(tx) = stream_tx {
                                                if tx.send(delta).is_err() {
                                                    return Err(AgyError::ClientDisconnected);
                                                }
                                                emitted_any_delta = true;
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        "result" => {
                            final_result = env.result;
                        }
                        _ => {}
                    }
                }
            }

            let status = child.wait().await.map_err(|e| AgyError::Io {
                emitted_any_delta,
                message: e.to_string(),
            })?;

            let payload = match final_result {
                Some(p) => p,
                None => {
                    let stderr_txt = collect_stderr(&stderr_tail).await;
                    return Err(AgyError::ProcessDied {
                        emitted_any_delta,
                        stderr: if stderr_txt.is_empty() {
                            format!("oneshot exited with {status} without result event")
                        } else {
                            stderr_txt
                        },
                    });
                }
            };

            if !payload.status.eq_ignore_ascii_case("SUCCESS") {
                let message = payload
                    .error
                    .filter(|s| !s.is_empty())
                    .unwrap_or_else(|| format!("agy returned status {}", payload.status));
                return Err(AgyError::TurnFailed {
                    status: payload.status,
                    message,
                });
            }

            let usage = payload.usage.map(usage_from_agy).unwrap_or_default();
            Ok(TurnOutput {
                response_text: payload.response,
                structured_output: payload.structured_output,
                usage,
                conversation_id: payload.conversation_id,
                agy_turn_ms: t_start.elapsed().as_millis() as u64,
                spawn_ms: 0,
                session_reused: false,
                mode_used: "oneshot",
                emitted_any_delta,
            })
        })
        .await;

        return match res {
            Ok(inner) => inner,
            Err(_) => Err(AgyError::Timeout {
                timeout_secs: timeout.as_secs(),
            }),
        };
    }

    // Non-streaming `--output-format json` path.
    let res = tokio::time::timeout(timeout, async {
        let mut all_lines = Vec::new();
        let mut line = String::new();
        loop {
            line.clear();
            let n = reader.read_line(&mut line).await.map_err(|e| AgyError::Io {
                emitted_any_delta: false,
                message: e.to_string(),
            })?;
            if n == 0 {
                break;
            }
            let trimmed = line.trim();
            if !trimmed.is_empty() {
                all_lines.push(trimmed.to_string());
            }
        }

        let status = child.wait().await.map_err(|e| AgyError::Io {
            emitted_any_delta: false,
            message: e.to_string(),
        })?;

        let parsed = all_lines
            .iter()
            .rev()
            .find_map(|l| serde_json::from_str::<AgyResultPayload>(l).ok())
            .or_else(|| {
                let joined = all_lines.join("\n");
                serde_json::from_str::<AgyResultPayload>(&joined).ok()
            });

        let payload = match parsed {
            Some(p) => p,
            None => {
                let stderr_txt = collect_stderr(&stderr_tail).await;
                let msg = if !stderr_txt.is_empty() {
                    stderr_txt
                } else {
                    format!(
                        "agy exited with {status} and unparseable stdout: {}",
                        all_lines.join(" | ")
                    )
                };
                return Err(AgyError::ProtocolError { message: msg });
            }
        };

        if !payload.status.eq_ignore_ascii_case("SUCCESS") {
            let message = payload
                .error
                .filter(|s| !s.is_empty())
                .unwrap_or_else(|| format!("agy returned status {}", payload.status));
            return Err(AgyError::TurnFailed {
                status: payload.status,
                message,
            });
        }

        let usage = payload.usage.map(usage_from_agy).unwrap_or_default();
        Ok(TurnOutput {
            response_text: payload.response,
            structured_output: payload.structured_output,
            usage,
            conversation_id: payload.conversation_id,
            agy_turn_ms: t_start.elapsed().as_millis() as u64,
            spawn_ms: 0,
            session_reused: false,
            mode_used: "oneshot",
            emitted_any_delta: false,
        })
    })
    .await;

    match res {
        Ok(inner) => inner,
        Err(_) => Err(AgyError::Timeout {
            timeout_secs: timeout.as_secs(),
        }),
    }
}

fn usage_from_agy(u: AgyUsage) -> Usage {
    Usage {
        prompt_tokens: u.input_tokens,
        completion_tokens: u.output_tokens,
        total_tokens: u.total_tokens.max(u.input_tokens.saturating_add(u.output_tokens)),
    }
}

fn spawn_stderr_drainer(stderr: tokio::process::ChildStderr) -> Arc<Mutex<VecDeque<String>>> {
    let buf = Arc::new(Mutex::new(VecDeque::with_capacity(STDERR_TAIL_LINES)));
    let buf_clone = Arc::clone(&buf);
    tokio::spawn(async move {
        let mut reader = BufReader::new(stderr);
        let mut line = String::new();
        loop {
            line.clear();
            match reader.read_line(&mut line).await {
                Ok(0) | Err(_) => break,
                Ok(_) => {
                    let trimmed = line.trim().to_string();
                    if trimmed.is_empty() {
                        continue;
                    }
                    let mut guard = buf_clone.lock().await;
                    if guard.len() >= STDERR_TAIL_LINES {
                        guard.pop_front();
                    }
                    guard.push_back(trimmed);
                }
            }
        }
    });
    buf
}

async fn collect_stderr(buf: &Mutex<VecDeque<String>>) -> String {
    let guard = buf.lock().await;
    guard.iter().cloned().collect::<Vec<_>>().join("\n")
}

fn looks_like_stream_json_unsupported(stderr: &str) -> bool {
    let lower = stderr.to_ascii_lowercase();
    lower.contains("flag provided but not defined: -input-format")
        || lower.contains("unknown flag: --input-format")
        || lower.contains("unsupported input format")
}

// ---------------------------------------------------------------------------
// WorkerPool & cached `agy models` discovery
// ---------------------------------------------------------------------------

struct CachedModels {
    fetched_at: Instant,
    models: Vec<ModelObject>,
}

pub struct AgyManager {
    config: ProxyConfig,
    image_root: PathBuf,
    idle_workers: Mutex<Vec<PersistentWorker>>,
    prewarming_keys: Mutex<HashSet<WorkerKey>>,
    active_requests: AtomicUsize,
    models_cache: RwLock<Option<CachedModels>>,
}

impl AgyManager {
    pub fn new(config: ProxyConfig, image_root: PathBuf) -> Arc<Self> {
        Arc::new(Self {
            config,
            image_root,
            idle_workers: Mutex::new(Vec::new()),
            prewarming_keys: Mutex::new(HashSet::new()),
            active_requests: AtomicUsize::new(0),
            models_cache: RwLock::new(None),
        })
    }

    pub fn config(&self) -> &ProxyConfig {
        &self.config
    }

    pub fn image_root(&self) -> &Path {
        &self.image_root
    }

    pub fn active_requests(&self) -> usize {
        self.active_requests.load(Ordering::Relaxed)
    }

    /// Prune any exited idle workers and return the live warm session count.
    pub async fn warm_session_count(&self) -> usize {
        let mut pool = self.idle_workers.lock().await;
        pool.retain_mut(|w| w.is_alive());
        pool.len()
    }

    /// Spawn a background task to pre-warm a default persistent session at startup.
    pub fn spawn_prewarm(self: &Arc<Self>, key: WorkerKey) {
        if self.config.mode != ProxyMode::Persistent || self.config.max_warm_sessions == 0 {
            return;
        }
        let mgr = Arc::clone(self);
        tokio::spawn(async move {
            {
                let mut pre = mgr.prewarming_keys.lock().await;
                if !pre.insert(key.clone()) {
                    return;
                }
            }
            let result = PersistentWorker::spawn(
                &mgr.config.agy_bin,
                &mgr.image_root,
                key.clone(),
                mgr.config.timeout(),
            )
            .await;

            {
                let mut pre = mgr.prewarming_keys.lock().await;
                pre.remove(&key);
            }

            match result {
                Ok((worker, spawn_ms)) => {
                    info!(
                        model = %key.model,
                        effort = %key.effort.as_str(),
                        has_schema = key.json_schema.is_some(),
                        spawn_ms,
                        "pre-warmed persistent agy session ready"
                    );
                    mgr.return_worker(worker).await;
                }
                Err(err) => {
                    warn!(
                        model = %key.model,
                        error = %err,
                        "background pre-warm failed; will retry on demand"
                    );
                }
            }
        });
    }

    /// Gracefully shut down all idle persistent workers (closing their stdin).
    pub async fn shutdown(&self) {
        let mut pool = self.idle_workers.lock().await;
        pool.clear();
    }

    /// Resolve requested model name against proxy configuration.
    pub fn resolve_model(&self, requested: Option<&str>) -> String {
        if self.config.force_default_model {
            return self.config.default_model.clone();
        }
        match requested.map(str::trim) {
            Some(m) if !m.is_empty() && !m.eq_ignore_ascii_case("default") => m.to_string(),
            _ => self.config.default_model.clone(),
        }
    }

    /// Execute one chat completion turn using persistent worker pool (with automatic respawn &
    /// oneshot fallback) or direct oneshot `--print` mode.
    pub async fn execute_turn(
        self: &Arc<Self>,
        model: String,
        json_schema: Option<String>,
        prompt: &str,
        extra_dir: Option<&Path>,
        stream_tx: Option<&mpsc::UnboundedSender<String>>,
    ) -> Result<TurnOutput, AgyError> {
        let _active = ActiveGuard::new(&self.active_requests);
        let key = WorkerKey {
            model,
            effort: self.config.effort,
            json_schema,
            sandbox: self.config.sandbox,
        };

        if self.config.mode == ProxyMode::Oneshot {
            return run_oneshot(
                &self.config.agy_bin,
                &self.image_root,
                extra_dir,
                &key,
                prompt,
                self.config.timeout(),
                stream_tx,
            )
            .await;
        }

        // Persistent mode: try checkout from warm pool first.
        let (mut worker, spawn_ms, reused) = match self.checkout_worker(&key).await {
            Some(w) => (w, 0, true),
            None => match PersistentWorker::spawn(
                &self.config.agy_bin,
                &self.image_root,
                key.clone(),
                self.config.timeout(),
            )
            .await
            {
                Ok((w, ms)) => (w, ms, false),
                Err(AgyError::StreamJsonUnsupported(reason)) => {
                    warn!(
                        reason = %reason,
                        "stream-json unsupported by agy binary; falling back to oneshot --print"
                    );
                    return run_oneshot(
                        &self.config.agy_bin,
                        &self.image_root,
                        extra_dir,
                        &key,
                        prompt,
                        self.config.timeout(),
                        stream_tx,
                    )
                    .await;
                }
                Err(err) => return Err(err),
            },
        };

        let first_attempt = worker
            .run_turn(prompt, self.config.timeout(), stream_tx, spawn_ms, reused)
            .await;

        let (output, final_worker) = match first_attempt {
            Ok(out) => (out, worker),
            Err(err) if reused && err.is_retryable_stale_worker() => {
                // Reused warm session died before emitting anything: drop it and auto-respawn once.
                warn!(
                    model = %key.model,
                    error = %err,
                    "stale persistent agy worker died before response; auto-respawning fresh worker"
                );
                drop(worker);

                let (mut fresh, fresh_spawn_ms) = match PersistentWorker::spawn(
                    &self.config.agy_bin,
                    &self.image_root,
                    key.clone(),
                    self.config.timeout(),
                )
                .await
                {
                    Ok(pair) => pair,
                    Err(AgyError::StreamJsonUnsupported(_)) => {
                        return run_oneshot(
                            &self.config.agy_bin,
                            &self.image_root,
                            extra_dir,
                            &key,
                            prompt,
                            self.config.timeout(),
                            stream_tx,
                        )
                        .await;
                    }
                    Err(spawn_err) => return Err(spawn_err),
                };

                let out = fresh
                    .run_turn(
                        prompt,
                        self.config.timeout(),
                        stream_tx,
                        fresh_spawn_ms,
                        false,
                    )
                    .await?;
                (out, fresh)
            }
            Err(err) => {
                // Drop failed/timed-out worker so corrupt state never re-enters the pool.
                drop(worker);
                return Err(err);
            }
        };

        let max_turns = self.config.max_turns_per_session;
        if self.config.max_warm_sessions > 0
            && (max_turns == 0 || final_worker.turns_completed < max_turns)
        {
            self.return_worker(final_worker).await;
        } else {
            // Gracefully retire worker that hit `max_turns_per_session` and pre-warm a replacement
            // in the background so the next tick still hits a warm session.
            debug!(
                model = %key.model,
                turns = final_worker.turns_completed,
                "rotating persistent agy session after reaching max turns"
            );
            drop(final_worker);
            if self.config.max_warm_sessions > 0 {
                self.spawn_prewarm(key);
            }
        }

        Ok(output)
    }

    async fn checkout_worker(&self, key: &WorkerKey) -> Option<PersistentWorker> {
        let mut pool = self.idle_workers.lock().await;
        pool.retain_mut(|w| w.is_alive());
        let pos = pool.iter().rposition(|w| &w.key == key)?;
        Some(pool.swap_remove(pos))
    }

    async fn return_worker(&self, mut worker: PersistentWorker) {
        if !worker.is_alive() || self.config.max_warm_sessions == 0 {
            return;
        }
        let mut pool = self.idle_workers.lock().await;
        pool.retain_mut(|w| w.is_alive());
        while pool.len() >= self.config.max_warm_sessions {
            // Evict least-recently-used worker.
            if let Some((oldest_idx, _)) = pool
                .iter()
                .enumerate()
                .min_by_key(|(_, w)| w.last_used)
            {
                pool.swap_remove(oldest_idx);
            } else {
                break;
            }
        }
        pool.push(worker);
    }

    /// Return OpenAI-compatible model objects queried from `<agy_bin> models` and cached in memory.
    pub async fn list_models(&self) -> Vec<ModelObject> {
        let ttl = self.config.model_cache_ttl();
        {
            let guard = self.models_cache.read().await;
            if let Some(cached) = guard.as_ref() {
                if cached.fetched_at.elapsed() < ttl {
                    return cached.models.clone();
                }
            }
        }

        match fetch_agy_models(&self.config.agy_bin, Duration::from_secs(15)).await {
            Ok(models) if !models.is_empty() => {
                let mut guard = self.models_cache.write().await;
                *guard = Some(CachedModels {
                    fetched_at: Instant::now(),
                    models: models.clone(),
                });
                models
            }
            Ok(_) | Err(_) => {
                // Fall back to stale cache or default model if `agy models` fails transiently.
                let guard = self.models_cache.read().await;
                if let Some(cached) = guard.as_ref() {
                    return cached.models.clone();
                }
                vec![ModelObject {
                    id: self.config.default_model.clone(),
                    object: "model".to_string(),
                    created: unix_now(),
                    owned_by: "antigravity-cli".to_string(),
                    display_name: None,
                }]
            }
        }
    }
}

struct ActiveGuard<'a>(&'a AtomicUsize);

impl<'a> ActiveGuard<'a> {
    fn new(counter: &'a AtomicUsize) -> Self {
        counter.fetch_add(1, Ordering::Relaxed);
        Self(counter)
    }
}

impl Drop for ActiveGuard<'_> {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::Relaxed);
    }
}

async fn fetch_agy_models(agy_bin: &str, timeout: Duration) -> Result<Vec<ModelObject>, AgyError> {
    let mut cmd = Command::new(agy_bin);
    cmd.arg("models")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .kill_on_drop(true);

    let output = tokio::time::timeout(timeout, cmd.output())
        .await
        .map_err(|_| AgyError::Timeout {
            timeout_secs: timeout.as_secs(),
        })?
        .map_err(|source| AgyError::SpawnIo {
            bin: agy_bin.to_string(),
            source,
        })?;

    if !output.status.success() {
        return Err(AgyError::ProtocolError {
            message: format!("agy models exited with {}", output.status),
        });
    }

    let stdout = String::from_utf8_lossy(&output.stdout);
    Ok(parse_agy_models_output(&stdout))
}

/// Parse stdout of `agy models` (`<slug>\t<Display Name>` or whitespace-separated lines),
/// safely stripping any ANSI escape codes or terminal carriage returns.
pub fn parse_agy_models_output(stdout: &str) -> Vec<ModelObject> {
    let now = unix_now();
    let mut models = Vec::new();
    let mut seen = HashSet::new();

    for raw_line in stdout.lines() {
        // Keep text after the last `\r` in case a progress spinner shared stdout.
        let segment = raw_line.rsplit('\r').next().unwrap_or(raw_line);
        let clean = strip_ansi_codes(segment);
        let trimmed = clean.trim();
        if trimmed.is_empty()
            || trimmed.starts_with("Fetching ")
            || trimmed.starts_with("Available ")
            || trimmed.starts_with("Usage:")
        {
            continue;
        }

        let (id, display_name) = if let Some((left, right)) = trimmed.split_once('\t') {
            let id = left.trim();
            let name = right.trim();
            (
                id,
                if name.is_empty() {
                    None
                } else {
                    Some(name.to_string())
                },
            )
        } else {
            let mut iter = trimmed.split_whitespace();
            let Some(id) = iter.next() else {
                continue;
            };
            let rest = trimmed[id.len()..].trim();
            (
                id,
                if rest.is_empty() {
                    None
                } else {
                    Some(rest.to_string())
                },
            )
        };

        if !id.is_empty()
            && id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'/'))
            && seen.insert(id.to_string())
        {
            models.push(ModelObject {
                id: id.to_string(),
                object: "model".to_string(),
                created: now,
                owned_by: "antigravity-cli".to_string(),
                display_name,
            });
        }
    }

    models
}

fn strip_ansi_codes(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut chars = input.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '\x1b' {
            if matches!(chars.peek(), Some('[')) {
                chars.next();
                for ch in chars.by_ref() {
                    if ('@'..='~').contains(&ch) {
                        break;
                    }
                }
            }
        } else {
            out.push(c);
        }
    }
    out
}

pub fn unix_now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}
