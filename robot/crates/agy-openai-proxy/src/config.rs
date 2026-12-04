use std::net::SocketAddr;
use std::path::PathBuf;
use std::time::Duration;

use clap::{Parser, ValueEnum};
use serde::{Deserialize, Serialize};

/// Execution mode for the underlying `agy` CLI child process.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, ValueEnum, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ProxyMode {
    /// Keep warm `agy --input-format stream-json --output-format stream-json` workers alive
    /// across requests to eliminate ~1.5s CLI startup overhead; automatically respawns dead
    /// workers and falls back to `oneshot` if `stream-json` is unsupported.
    Persistent,
    /// Spawn a fresh `agy --print` subprocess per request.
    Oneshot,
}

impl ProxyMode {
    pub fn as_str(self) -> &'static str {
        match self {
            ProxyMode::Persistent => "persistent",
            ProxyMode::Oneshot => "oneshot",
        }
    }
}

/// Reasoning effort forwarded to `agy --effort`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, ValueEnum, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Effort {
    Low,
    Medium,
    High,
    Xhigh,
    Max,
}

impl Effort {
    pub fn as_str(self) -> &'static str {
        match self {
            Effort::Low => "low",
            Effort::Medium => "medium",
            Effort::High => "high",
            Effort::Xhigh => "xhigh",
            Effort::Max => "max",
        }
    }
}

/// Ultra-low-overhead OpenAI-compatible HTTP proxy wrapping the local `agy` CLI harness.
#[derive(Debug, Clone, Parser)]
#[command(name = "agy-openai-proxy", version, about)]
pub struct ProxyConfig {
    /// Address and port to bind the HTTP server to.
    #[arg(long, env = "AGY_PROXY_LISTEN", default_value = "127.0.0.1:8787")]
    pub listen: SocketAddr,

    /// Path or executable name of the local `agy` CLI binary.
    #[arg(long, env = "AGY_PROXY_AGY_BIN", default_value = "agy")]
    pub agy_bin: String,

    /// Default `agy` model slug used when the OpenAI request omits `model` or passes "default".
    #[arg(
        long,
        env = "AGY_PROXY_DEFAULT_MODEL",
        default_value = "gemini-4-hydrogen-low"
    )]
    pub default_model: String,

    /// Always override the incoming request's `model` field with `--default-model`.
    #[arg(long, env = "AGY_PROXY_FORCE_DEFAULT_MODEL", default_value_t = false)]
    pub force_default_model: bool,

    /// Reasoning effort passed to `agy --effort`.
    #[arg(long, env = "AGY_PROXY_EFFORT", value_enum, default_value_t = Effort::Low)]
    pub effort: Effort,

    /// Execution mode (`persistent` warm `stream-json` worker pool or `oneshot` `--print`).
    #[arg(long, env = "AGY_PROXY_MODE", value_enum, default_value_t = ProxyMode::Persistent)]
    pub mode: ProxyMode,

    /// Maximum seconds to wait for a single `agy` turn before aborting with 504 Gateway Timeout.
    #[arg(long, env = "AGY_PROXY_TIMEOUT_SECS", default_value_t = 60)]
    pub timeout_secs: u64,

    /// Run `agy` with `--sandbox`, `--disable-slash-commands`, and strict read-only `--settings`
    /// denying shell commands, file writes, URLs, and MCP tools while allowing reads of decoded
    /// camera frames in `--image-dir`.
    #[arg(
        long,
        env = "AGY_PROXY_SANDBOX",
        num_args = 0..=1,
        default_missing_value = "true",
        default_value_t = true
    )]
    pub sandbox: bool,

    /// RAM-backed root directory for decoded multimodal image frames (falls back to OS temp dir
    /// if `/dev/shm` is unavailable). Per-request subdirectories are removed automatically on drop.
    #[arg(
        long,
        env = "AGY_PROXY_IMAGE_DIR",
        default_value = "/dev/shm/agy-openai-proxy"
    )]
    pub image_dir: PathBuf,

    /// Maximum number of idle warm persistent `agy` sessions retained in the pool.
    #[arg(long, env = "AGY_PROXY_MAX_WARM_SESSIONS", default_value_t = 4)]
    pub max_warm_sessions: usize,

    /// Maximum turns served by a single persistent `agy` session before rotating to a fresh
    /// pre-warmed worker (`0` = unlimited, `1` = strictly stateless pre-warmed standby).
    #[arg(long, env = "AGY_PROXY_MAX_TURNS_PER_SESSION", default_value_t = 24)]
    pub max_turns_per_session: u64,

    /// Pre-warm one default persistent session in the background at server startup.
    #[arg(
        long,
        env = "AGY_PROXY_PREWARM",
        num_args = 0..=1,
        default_missing_value = "true",
        default_value_t = true
    )]
    pub prewarm: bool,

    /// TTL in seconds for caching `agy models` output served by `GET /v1/models`.
    #[arg(long, env = "AGY_PROXY_MODEL_CACHE_SECS", default_value_t = 300)]
    pub model_cache_secs: u64,

    /// Maximum decoded byte size allowed per base64 image attachment (default 20 MiB).
    #[arg(
        long,
        env = "AGY_PROXY_MAX_IMAGE_BYTES",
        default_value_t = 20 * 1024 * 1024
    )]
    pub max_image_bytes: usize,
}

impl ProxyConfig {
    pub fn timeout(&self) -> Duration {
        Duration::from_secs(self.timeout_secs.max(1))
    }

    pub fn model_cache_ttl(&self) -> Duration {
        Duration::from_secs(self.model_cache_secs)
    }

    /// Resolve a writable root directory for decoded camera frames, preferring `self.image_dir`
    /// (`/dev/shm/agy-openai-proxy`) and falling back to the OS temp directory if unavailable.
    pub fn resolve_image_root(&self) -> std::io::Result<PathBuf> {
        if std::fs::create_dir_all(&self.image_dir).is_ok() {
            return Ok(self.image_dir.clone());
        }
        let fallback = std::env::temp_dir().join("agy-openai-proxy");
        std::fs::create_dir_all(&fallback)?;
        Ok(fallback)
    }
}
