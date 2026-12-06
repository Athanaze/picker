//! Axum 0.8 HTTP/JSON/MJPEG/WebSocket robot control, telemetry, and Mission Control endpoints.

use std::convert::Infallible;
use std::sync::Arc;
use std::time::Duration;

use axum::body::Body;
use axum::extract::{Path, State};
use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use bytes::Bytes;
use picker_cam::{CameraControl, CameraControlError, CameraStats};
use picker_core::{monotonic_us, ArmHandState, CrashEvent, RobotAction, SafetyError};
use picker_pcb::CrashKind;
use serde::{Deserialize, Serialize};
use tokio_stream::wrappers::WatchStream;
use tokio_stream::StreamExt;

use crate::agent::{AgentConfigUpdate, AgentLoopError, AgentStatus};
use crate::state::{AppState, LocalActionError};
use crate::ws;

pub use crate::state::StateResponse;

/// Zero-copy `Bytes` owner wrapping `Arc<Vec<u8>>` directly from `CapturedFrame`!
struct ArcBytes(Arc<Vec<u8>>);

impl AsRef<[u8]> for ArcBytes {
    #[inline]
    fn as_ref(&self) -> &[u8] {
        self.0.as_slice()
    }
}

#[derive(Debug, Serialize, Deserialize)]
pub struct HealthResponse {
    pub status: String,
    pub mode: String,
    pub uptime_us: u64,
    pub estop_latched: bool,
    pub pcb_online: bool,
    pub cameras_count: usize,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct CameraInfo {
    pub stats: CameraStats,
    pub latest_url: String,
    pub stream_url: String,
    #[serde(default)]
    pub ws_url: String,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct CameraControlResponse {
    pub ok: bool,
    pub camera: String,
    pub command: CameraControl,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ActionResponse {
    pub ok: bool,
    pub dispatched_us: u64,
    pub action_count: u64,
    pub arm_hand: ArmHandState,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct EstopResponse {
    pub ok: bool,
    pub estop_latched: bool,
    pub crash: Option<CrashEvent>,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ClearEstopRequest {
    pub confirm_token: String,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ErrorBody {
    pub error: String,
    pub detail: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub crash: Option<CrashEvent>,
}

/// Builds the complete Axum router for the Picker robot server + embedded Mission Control UI.
pub fn build_router(state: Arc<AppState>) -> Router {
    Router::new()
        .merge(picker_ui::router())
        .route("/health", get(get_health))
        .route("/state", get(get_state))
        .route("/cameras", get(get_cameras))
        .route("/cameras/{name}/latest.jpg", get(get_camera_latest_jpeg))
        .route("/cameras/{name}/stream.mjpg", get(get_camera_stream_mjpg))
        .route("/cameras/{name}/control", post(post_camera_control))
        .route("/action", post(post_action))
        .route("/estop", post(post_estop))
        .route("/estop/clear", post(post_estop_clear))
        .route("/mock/crash", post(post_mock_crash))
        .route("/agent/status", get(get_agent_status))
        .route("/agent/config", post(post_agent_config))
        .route("/agent/step", post(post_agent_step))
        .route("/ws/cam/{name}", get(ws::ws_camera))
        .route("/ws/telemetry", get(ws::ws_telemetry))
        .with_state(state)
}

async fn get_health(State(state): State<Arc<AppState>>) -> Json<HealthResponse> {
    let now = monotonic_us();
    Json(HealthResponse {
        status: "ok".to_string(),
        mode: state.mode.clone(),
        uptime_us: now.saturating_sub(state.started_us),
        estop_latched: state.safety.is_latched(),
        pcb_online: state.pcb_hub.is_online(),
        cameras_count: state.cameras.len(),
    })
}

async fn get_state(State(state): State<Arc<AppState>>) -> Json<StateResponse> {
    Json(state.telemetry_snapshot())
}

async fn get_cameras(State(state): State<Arc<AppState>>) -> Json<Vec<CameraInfo>> {
    let cams = state
        .cameras
        .list_stats()
        .into_iter()
        .map(|stats| {
            let latest_url = format!("/cameras/{}/latest.jpg", stats.name);
            let stream_url = format!("/cameras/{}/stream.mjpg", stats.name);
            let ws_url = format!("/ws/cam/{}", stats.name);
            CameraInfo {
                stats,
                latest_url,
                stream_url,
                ws_url,
            }
        })
        .collect();
    Json(cams)
}

async fn get_camera_latest_jpeg(
    State(state): State<Arc<AppState>>,
    Path(name): Path<String>,
) -> Response {
    let Some(slot) = state.cameras.get(&name) else {
        return (
            StatusCode::NOT_FOUND,
            Json(ErrorBody {
                error: "camera_not_found".to_string(),
                detail: format!("camera '{name}' is not registered"),
                crash: None,
            }),
        )
            .into_response();
    };
    let Some(frame) = slot.latest() else {
        return (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(ErrorBody {
                error: "no_frame_yet".to_string(),
                detail: format!("camera '{name}' has not produced a frame yet"),
                crash: None,
            }),
        )
            .into_response();
    };

    let mut headers = HeaderMap::new();
    headers.insert(
        header::CONTENT_TYPE,
        HeaderValue::from_static("image/jpeg"),
    );
    headers.insert(
        header::CACHE_CONTROL,
        HeaderValue::from_static("no-store, no-cache, must-revalidate"),
    );
    if let Ok(v) = HeaderValue::from_str(&frame.seq.to_string()) {
        headers.insert("x-frame-seq", v);
    }
    if let Ok(v) = HeaderValue::from_str(&frame.capture_us.to_string()) {
        headers.insert("x-capture-us", v);
    }
    // True zero-copy ownership transfer of Arc<Vec<u8>> into HTTP body Bytes!
    let body = Bytes::from_owner(ArcBytes(frame.jpeg));
    (StatusCode::OK, headers, body).into_response()
}

async fn get_camera_stream_mjpg(
    State(state): State<Arc<AppState>>,
    Path(name): Path<String>,
) -> Response {
    let Some(slot) = state.cameras.get(&name) else {
        return (
            StatusCode::NOT_FOUND,
            Json(ErrorBody {
                error: "camera_not_found".to_string(),
                detail: format!("camera '{name}' is not registered"),
                crash: None,
            }),
        )
            .into_response();
    };

    let rx = slot.subscribe();
    let stream = WatchStream::new(rx).filter_map(|maybe_frame| {
        let frame = maybe_frame?;
        let mut part = Vec::with_capacity(96 + frame.jpeg.len());
        part.extend_from_slice(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ");
        part.extend_from_slice(frame.jpeg.len().to_string().as_bytes());
        part.extend_from_slice(b"\r\n\r\n");
        part.extend_from_slice(frame.jpeg.as_slice());
        part.extend_from_slice(b"\r\n");
        Some(Ok::<Bytes, Infallible>(Bytes::from(part)))
    });

    let mut headers = HeaderMap::new();
    headers.insert(
        header::CONTENT_TYPE,
        HeaderValue::from_static("multipart/x-mixed-replace; boundary=frame"),
    );
    headers.insert(
        header::CACHE_CONTROL,
        HeaderValue::from_static("no-store, no-cache, must-revalidate"),
    );
    (StatusCode::OK, headers, Body::from_stream(stream)).into_response()
}

async fn post_camera_control(
    State(state): State<Arc<AppState>>,
    Path(name): Path<String>,
    Json(cmd): Json<CameraControl>,
) -> Response {
    match state.cameras.send_control(&name, cmd.clone()) {
        Ok(()) => (
            StatusCode::OK,
            Json(CameraControlResponse {
                ok: true,
                camera: name,
                command: cmd,
            }),
        )
            .into_response(),
        Err(err) => {
            let (status, code) = match &err {
                CameraControlError::NotFound(_) => (StatusCode::NOT_FOUND, "camera_not_found"),
                CameraControlError::Unsupported(_) => {
                    (StatusCode::BAD_REQUEST, "camera_control_unsupported")
                }
                CameraControlError::InvalidParam(_) => {
                    (StatusCode::BAD_REQUEST, "invalid_camera_control")
                }
                CameraControlError::QueueFull(_) | CameraControlError::ChannelClosed(_) => {
                    (StatusCode::SERVICE_UNAVAILABLE, "camera_control_unavailable")
                }
            };
            (
                status,
                Json(ErrorBody {
                    error: code.to_string(),
                    detail: err.to_string(),
                    crash: None,
                }),
            )
                .into_response()
        }
    }
}

async fn post_action(
    State(state): State<Arc<AppState>>,
    Json(action): Json<RobotAction>,
) -> Response {
    match state.dispatch_action(&action) {
        Ok(dispatch) => (
            StatusCode::OK,
            Json(ActionResponse {
                ok: true,
                dispatched_us: dispatch.dispatched_us,
                action_count: dispatch.action_count,
                arm_hand: dispatch.arm_hand,
            }),
        )
            .into_response(),
        Err(LocalActionError::Safety(err)) => safety_error_response(err),
        Err(LocalActionError::Actuator(detail)) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(ErrorBody {
                error: "actuator_error".to_string(),
                detail,
                crash: None,
            }),
        )
            .into_response(),
    }
}

fn safety_error_response(err: SafetyError) -> Response {
    match err {
        SafetyError::EstopLatched(ev) => (
            StatusCode::LOCKED, // HTTP 423 Locked!
            Json(ErrorBody {
                error: "estop_latched".to_string(),
                detail: format!(
                    "E-STOP active ({:?}, latency={} us); explicit human /estop/clear required",
                    ev.reason, ev.latency_us
                ),
                crash: Some(ev),
            }),
        )
            .into_response(),
        SafetyError::InvalidAction(v) => (
            StatusCode::BAD_REQUEST,
            Json(ErrorBody {
                error: "invalid_action".to_string(),
                detail: v.to_string(),
                crash: None,
            }),
        )
            .into_response(),
        SafetyError::TelemetryStale { .. } | SafetyError::CorridorTagStale { .. } => (
            StatusCode::CONFLICT,
            Json(ErrorBody {
                error: "sensor_stale".to_string(),
                detail: err.to_string(),
                crash: None,
            }),
        )
            .into_response(),
        SafetyError::InvalidConfirmToken => (
            StatusCode::FORBIDDEN,
            Json(ErrorBody {
                error: "forbidden".to_string(),
                detail: err.to_string(),
                crash: None,
            }),
        )
            .into_response(),
    }
}

async fn get_agent_status(State(state): State<Arc<AppState>>) -> Json<AgentStatus> {
    Json(state.agent.status())
}

async fn post_agent_config(
    State(state): State<Arc<AppState>>,
    Json(update): Json<AgentConfigUpdate>,
) -> Response {
    match state.agent.configure(&state, update) {
        Ok(status) => (StatusCode::OK, Json(status)).into_response(),
        Err(err) => (
            StatusCode::BAD_REQUEST,
            Json(ErrorBody {
                error: "invalid_agent_config".to_string(),
                detail: err.to_string(),
                crash: None,
            }),
        )
            .into_response(),
    }
}

async fn post_agent_step(State(state): State<Arc<AppState>>) -> Response {
    match state.agent.step_once(Arc::clone(&state)).await {
        Ok(resp) => (StatusCode::OK, Json(resp)).into_response(),
        Err(AgentLoopError::InvalidConfig(detail)) => (
            StatusCode::BAD_REQUEST,
            Json(ErrorBody {
                error: "invalid_agent_config".to_string(),
                detail,
                crash: None,
            }),
        )
            .into_response(),
        Err(AgentLoopError::Safety(err)) => safety_error_response(err),
        Err(err) => (
            StatusCode::BAD_GATEWAY,
            Json(ErrorBody {
                error: "agent_step_failed".to_string(),
                detail: err.to_string(),
                crash: None,
            }),
        )
            .into_response(),
    }
}

async fn post_estop(State(state): State<Arc<AppState>>) -> Json<EstopResponse> {
    let ev = state.safety.manual_estop();
    Json(EstopResponse {
        ok: true,
        estop_latched: state.safety.is_latched(),
        crash: Some(ev),
    })
}

async fn post_estop_clear(
    State(state): State<Arc<AppState>>,
    Json(req): Json<ClearEstopRequest>,
) -> Response {
    match state.safety.clear_estop(&req.confirm_token) {
        Ok(()) => {
            state.clear_pcb_latch();
            (
                StatusCode::OK,
                Json(EstopResponse {
                    ok: true,
                    estop_latched: state.safety.is_latched(),
                    crash: state.safety.last_crash(),
                }),
            )
                .into_response()
        }
        Err(err) => (
            StatusCode::FORBIDDEN,
            Json(ErrorBody {
                error: "invalid_confirm_token".to_string(),
                detail: err.to_string(),
                crash: state.safety.last_crash(),
            }),
        )
            .into_response(),
    }
}

async fn post_mock_crash(
    State(state): State<Arc<AppState>>,
    Json(kind): Json<CrashKind>,
) -> Response {
    let Some(mock_pcb) = &state.mock_pcb else {
        return (
            StatusCode::BAD_REQUEST,
            Json(ErrorBody {
                error: "mock_disabled".to_string(),
                detail: "POST /mock/crash is only available when running with --mock PCB source"
                    .to_string(),
                crash: None,
            }),
        )
            .into_response();
    };

    if matches!(kind, CrashKind::StaleDropout) {
        state.safety.set_motion_active(true);
    }
    mock_pcb.inject_crash(kind);

    if matches!(kind, CrashKind::StaleDropout) {
        // Wait for the live staleness watchdog (> 100 ms) to trip.
        for _ in 0..40 {
            if state.safety.is_latched() {
                break;
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    }

    (
        StatusCode::OK,
        Json(EstopResponse {
            ok: true,
            estop_latched: state.safety.is_latched(),
            crash: state.safety.last_crash(),
        }),
    )
        .into_response()
}
