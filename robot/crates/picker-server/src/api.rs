//! Axum 0.8 HTTP/JSON/MJPEG robot control & telemetry endpoints.

use std::convert::Infallible;
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::Duration;

use axum::body::Body;
use axum::extract::{Path, State};
use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use bytes::Bytes;
use picker_cam::CameraStats;
use picker_core::{
    monotonic_us, ArmHandState, CrashEvent, PcbTelemetry, RobotAction, SafetyError, SafetySnapshot,
    ROVER_NEUTRAL_US,
};
use picker_pcb::{CrashKind, PcbStatusJson};
use serde::{Deserialize, Serialize};
use tokio_stream::wrappers::WatchStream;
use tokio_stream::StreamExt;

use crate::state::AppState;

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
pub struct StateResponse {
    pub mode: String,
    pub host_us: u64,
    pub uptime_us: u64,
    pub pcb_online: bool,
    pub pcb_rx_samples: u64,
    pub pcb_bad_crc: u64,
    pub pcb: Option<PcbTelemetry>,
    pub pcb_status_json: Option<PcbStatusJson>,
    pub arm_hand: ArmHandState,
    pub safety: SafetySnapshot,
    pub cameras: Vec<CameraStats>,
    pub action_count: u64,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct CameraInfo {
    pub stats: CameraStats,
    pub latest_url: String,
    pub stream_url: String,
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

/// Builds the complete Axum router for the Picker robot server.
pub fn build_router(state: Arc<AppState>) -> Router {
    Router::new()
        .route("/health", get(get_health))
        .route("/state", get(get_state))
        .route("/cameras", get(get_cameras))
        .route("/cameras/{name}/latest.jpg", get(get_camera_latest_jpeg))
        .route("/cameras/{name}/stream.mjpg", get(get_camera_stream_mjpg))
        .route("/action", post(post_action))
        .route("/estop", post(post_estop))
        .route("/estop/clear", post(post_estop_clear))
        .route("/mock/crash", post(post_mock_crash))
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
    let now = monotonic_us();
    Json(StateResponse {
        mode: state.mode.clone(),
        host_us: now,
        uptime_us: now.saturating_sub(state.started_us),
        pcb_online: state.pcb_hub.is_online(),
        pcb_rx_samples: state.pcb_hub.rx_samples(),
        pcb_bad_crc: state.pcb_hub.bad_crc_count(),
        pcb: state.pcb_hub.latest(),
        pcb_status_json: state.pcb_hub.last_status(),
        arm_hand: state.actuator.state(),
        safety: state.safety.snapshot(),
        cameras: state.cameras.list_stats(),
        action_count: state.action_count.load(Ordering::Relaxed),
    })
}

async fn get_cameras(State(state): State<Arc<AppState>>) -> Json<Vec<CameraInfo>> {
    let cams = state
        .cameras
        .list_stats()
        .into_iter()
        .map(|stats| {
            let latest_url = format!("/cameras/{}/latest.jpg", stats.name);
            let stream_url = format!("/cameras/{}/stream.mjpg", stats.name);
            CameraInfo {
                stats,
                latest_url,
                stream_url,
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

async fn post_action(
    State(state): State<Arc<AppState>>,
    Json(action): Json<RobotAction>,
) -> Response {
    // Unoverridable safety gate checked BEFORE any servo/rover execution!
    if let Err(err) = state.safety.authorize_action(&action) {
        return match err {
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
        };
    }

    // Update motion watchdog state before executing physical motion.
    match action {
        RobotAction::MoveArm { .. }
        | RobotAction::MoveArmDelta { .. }
        | RobotAction::SetHand { .. } => {
            state.safety.set_motion_active(true);
        }
        RobotAction::SetRover { throttle_us, .. } => {
            let moving = throttle_us != ROVER_NEUTRAL_US;
            state
                .safety
                .set_rover_motion(moving, throttle_us > ROVER_NEUTRAL_US);
        }
        RobotAction::Stop => {
            state.safety.set_motion_active(false);
            state.safety.set_rover_motion(false, true);
        }
        RobotAction::Wait { .. } => {}
    }

    // Double-check latch right before hardware write to close any race window.
    if state.safety.is_latched() {
        let ev = state.safety.last_crash();
        return (
            StatusCode::LOCKED,
            Json(ErrorBody {
                error: "estop_latched".to_string(),
                detail: "E-STOP tripped concurrently before dispatch".to_string(),
                crash: ev,
            }),
        )
            .into_response();
    }

    match state.actuator.execute_authorized(&action) {
        Ok(arm_hand) => {
            let count = state.action_count.fetch_add(1, Ordering::Relaxed) + 1;
            (
                StatusCode::OK,
                Json(ActionResponse {
                    ok: true,
                    dispatched_us: monotonic_us(),
                    action_count: count,
                    arm_hand,
                }),
            )
                .into_response()
        }
        Err(err) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(ErrorBody {
                error: "actuator_error".to_string(),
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
