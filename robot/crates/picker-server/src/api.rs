//! Axum 0.8 HTTP/JSON/MJPEG/WebSocket robot control, telemetry, and Mission Control endpoints.

use std::convert::Infallible;
use std::sync::Arc;
use std::time::Duration;

use axum::body::Body;
use axum::extract::{Path, Query, State};
use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use bytes::Bytes;
use picker_cam::{CameraControl, CameraControlError, CameraStats};
use picker_core::{
    monotonic_us, ArmHandState, CamArmStatus, CrashEvent, RobotAction, SafetyError,
    CAM_ARM_HOME_PAN_DEG, CAM_ARM_HOME_PITCH_DEG,
};
use picker_pcb::CrashKind;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use tokio_stream::wrappers::WatchStream;
use tokio_stream::StreamExt;

use crate::agent::{AgentConfigUpdate, AgentLoopError, AgentStatus};
use crate::recorder::{Recorder, RecorderError, RecordingMeta};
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
    #[serde(default)]
    pub snapshot_url: String,
    pub stream_url: String,
    #[serde(default)]
    pub ws_url: String,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct CameraControlResponse {
    pub ok: bool,
    pub camera: String,
    pub command: CameraControl,
    #[serde(default)]
    pub rotation_deg: u16,
}

#[derive(Debug, Default, Deserialize)]
struct SnapshotQuery {
    #[serde(default)]
    raw: Option<String>,
}

impl SnapshotQuery {
    fn is_raw(&self) -> bool {
        matches!(
            self.raw.as_deref().map(str::trim),
            Some("1") | Some("true") | Some("TRUE") | Some("yes") | Some("YES")
        )
    }
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ActionResponse {
    pub ok: bool,
    pub dispatched_us: u64,
    pub action_count: u64,
    pub arm_hand: ArmHandState,
    #[serde(default)]
    pub cam_arm: CamArmStatus,
}

#[derive(Debug, Deserialize)]
pub struct CamArmMoveRequest {
    pub pan_deg: f32,
    pub pitch_deg: f32,
    #[serde(default)]
    pub speed_deg_s: Option<f32>,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct CamArmResponse {
    pub ok: bool,
    pub dispatched_us: u64,
    pub action_count: u64,
    pub cam_arm: CamArmStatus,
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
        .route("/cameras/{name}/snapshot.jpg", get(get_camera_snapshot_jpeg))
        .route("/cameras/{name}/stream.mjpg", get(get_camera_stream_mjpg))
        .route("/cameras/{name}/control", post(post_camera_control))
        .route("/action", post(post_action))
        .route("/cam-arm/status", get(get_cam_arm_status))
        .route("/cam-arm/move", post(post_cam_arm_move))
        .route("/cam-arm/home", post(post_cam_arm_home))
        .route("/cam-arm/relax", post(post_cam_arm_relax))
        .route("/estop", post(post_estop))
        .route("/estop/clear", post(post_estop_clear))
        .route("/mock/crash", post(post_mock_crash))
        .route("/agent/status", get(get_agent_status))
        .route("/agent/config", post(post_agent_config))
        .route("/agent/step", post(post_agent_step))
        .route("/ws/cam/{name}", get(ws::ws_camera))
        .route("/ws/telemetry", get(ws::ws_telemetry))
        .route("/ws/pcb", get(ws::ws_pcb))
        .route("/recordings", get(get_recordings))
        .route("/recordings/start", post(post_recording_start))
        .route("/recordings/stop", post(post_recording_stop))
        .route("/recordings/{id}/csv", get(get_recording_csv))
        .route("/recordings/{id}/series", get(get_recording_series))
        .with_state(state)
}

#[derive(Debug, Serialize, Deserialize)]
pub struct RecordingsResponse {
    pub dir: String,
    pub active: Option<RecordingMeta>,
    pub recordings: Vec<RecordingMeta>,
}

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct StartRecordingRequest {
    #[serde(default)]
    pub label: Option<String>,
}

#[derive(Debug, Deserialize)]
pub struct SeriesQuery {
    #[serde(default)]
    pub points: Option<usize>,
}

fn recorder_error_response(err: RecorderError) -> Response {
    let (status, code) = match &err {
        RecorderError::AlreadyRecording(_) => (StatusCode::CONFLICT, "already_recording"),
        RecorderError::NotRecording => (StatusCode::CONFLICT, "not_recording"),
        RecorderError::NotFound(_) => (StatusCode::NOT_FOUND, "recording_not_found"),
        RecorderError::InvalidId => (StatusCode::BAD_REQUEST, "invalid_recording_id"),
        RecorderError::Io(_) => (StatusCode::INTERNAL_SERVER_ERROR, "recording_io_error"),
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

/// Runs blocking recorder file I/O off the async runtime.
async fn recorder_blocking<T, F>(state: Arc<AppState>, f: F) -> Result<T, RecorderError>
where
    T: Send + 'static,
    F: FnOnce(&Recorder) -> Result<T, RecorderError> + Send + 'static,
{
    tokio::task::spawn_blocking(move || f(&state.recorder))
        .await
        .unwrap_or_else(|e| Err(RecorderError::Io(std::io::Error::other(e))))
}

async fn get_recordings(State(state): State<Arc<AppState>>) -> Response {
    match recorder_blocking(state, |r| {
        Ok(RecordingsResponse {
            dir: r.dir().display().to_string(),
            active: r.active(),
            recordings: r.list()?,
        })
    })
    .await
    {
        Ok(body) => Json(body).into_response(),
        Err(err) => recorder_error_response(err),
    }
}

async fn post_recording_start(
    State(state): State<Arc<AppState>>,
    body: Option<Json<StartRecordingRequest>>,
) -> Response {
    let label = body.and_then(|Json(b)| b.label);
    match recorder_blocking(state, move |r| r.start(label)).await {
        Ok(meta) => Json(meta).into_response(),
        Err(err) => recorder_error_response(err),
    }
}

async fn post_recording_stop(State(state): State<Arc<AppState>>) -> Response {
    match recorder_blocking(state, |r| r.stop()).await {
        Ok(meta) => Json(meta).into_response(),
        Err(err) => recorder_error_response(err),
    }
}

async fn get_recording_series(
    State(state): State<Arc<AppState>>,
    Path(id): Path<String>,
    Query(q): Query<SeriesQuery>,
) -> Response {
    let points = q.points.unwrap_or(1200);
    match recorder_blocking(state, move |r| r.series(&id, points)).await {
        Ok(series) => Json(series).into_response(),
        Err(err) => recorder_error_response(err),
    }
}

/// Streams the CSV in 64 KiB chunks (recordings can be hundreds of MB).
async fn get_recording_csv(State(state): State<Arc<AppState>>, Path(id): Path<String>) -> Response {
    let lookup_id = id.clone();
    let path = match recorder_blocking(state, move |r| r.csv_path(&lookup_id)).await {
        Ok(p) => p,
        Err(err) => return recorder_error_response(err),
    };
    let file = match tokio::fs::File::open(&path).await {
        Ok(f) => f,
        Err(err) => return recorder_error_response(RecorderError::Io(err)),
    };
    let len = file.metadata().await.map(|m| m.len()).ok();
    let stream = futures_util::stream::unfold(file, |mut file| async move {
        use tokio::io::AsyncReadExt;
        let mut buf = vec![0u8; 64 * 1024];
        match file.read(&mut buf).await {
            Ok(0) => None,
            Ok(n) => {
                buf.truncate(n);
                Some((Ok::<Bytes, std::io::Error>(Bytes::from(buf)), file))
            }
            Err(e) => Some((Err(e), file)),
        }
    });
    let mut resp = Response::new(Body::from_stream(stream));
    let headers = resp.headers_mut();
    headers.insert(
        header::CONTENT_TYPE,
        HeaderValue::from_static("text/csv; charset=utf-8"),
    );
    if let Ok(v) = HeaderValue::from_str(&format!("attachment; filename=\"{id}.csv\"")) {
        headers.insert(header::CONTENT_DISPOSITION, v);
    }
    if let Some(len) = len {
        headers.insert(header::CONTENT_LENGTH, HeaderValue::from(len));
    }
    resp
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
            let snapshot_url = format!("/cameras/{}/snapshot.jpg", stats.name);
            let stream_url = format!("/cameras/{}/stream.mjpg", stats.name);
            let ws_url = format!("/ws/cam/{}", stats.name);
            CameraInfo {
                stats,
                latest_url,
                snapshot_url,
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
    Query(query): Query<SnapshotQuery>,
) -> Response {
    serve_camera_jpeg_snapshot(&state, &name, query.is_raw()).await
}

async fn get_camera_snapshot_jpeg(
    State(state): State<Arc<AppState>>,
    Path(name): Path<String>,
    Query(query): Query<SnapshotQuery>,
) -> Response {
    serve_camera_jpeg_snapshot(&state, &name, query.is_raw()).await
}

async fn serve_camera_jpeg_snapshot(state: &AppState, name: &str, raw: bool) -> Response {
    let Some(slot) = state.cameras.get(name) else {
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

    if raw {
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
        headers.insert(header::CONTENT_TYPE, HeaderValue::from_static("image/jpeg"));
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
        headers.insert("x-rotation-deg", HeaderValue::from_static("0"));
        if let Ok(v) = HeaderValue::from_str(&slot.rotation_deg().to_string()) {
            headers.insert("x-configured-rotation-deg", v);
        }
        if let Ok(v) = HeaderValue::from_str(&frame.width.to_string()) {
            headers.insert("x-image-width", v);
        }
        if let Ok(v) = HeaderValue::from_str(&frame.height.to_string()) {
            headers.insert("x-image-height", v);
        }
        // True zero-copy ownership transfer of Arc<Vec<u8>> into HTTP body Bytes!
        let body = Bytes::from_owner(ArcBytes(frame.jpeg));
        return (StatusCode::OK, headers, body).into_response();
    }

    let Some(oriented_res) = slot.latest_oriented_jpeg_async().await else {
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

    match oriented_res {
        Ok(oriented) => {
            let mut headers = HeaderMap::new();
            headers.insert(header::CONTENT_TYPE, HeaderValue::from_static("image/jpeg"));
            headers.insert(
                header::CACHE_CONTROL,
                HeaderValue::from_static("no-store, no-cache, must-revalidate"),
            );
            if let Ok(v) = HeaderValue::from_str(&oriented.seq.to_string()) {
                headers.insert("x-frame-seq", v);
            }
            if let Ok(v) = HeaderValue::from_str(&oriented.capture_us.to_string()) {
                headers.insert("x-capture-us", v);
            }
            if let Ok(v) = HeaderValue::from_str(&oriented.rotation_deg.to_string()) {
                headers.insert("x-rotation-deg", v);
            }
            if let Ok(v) = HeaderValue::from_str(&oriented.width.to_string()) {
                headers.insert("x-image-width", v);
            }
            if let Ok(v) = HeaderValue::from_str(&oriented.height.to_string()) {
                headers.insert("x-image-height", v);
            }
            (StatusCode::OK, headers, oriented.jpeg).into_response()
        }
        Err(err) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(ErrorBody {
                error: "jpeg_rotate_failed".to_string(),
                detail: err.to_string(),
                crash: None,
            }),
        )
            .into_response(),
    }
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

fn camera_control_error_response(err: CameraControlError) -> Response {
    let (status, code) = match &err {
        CameraControlError::NotFound(_) => (StatusCode::NOT_FOUND, "camera_not_found"),
        CameraControlError::Unsupported(_) => {
            (StatusCode::BAD_REQUEST, "camera_control_unsupported")
        }
        CameraControlError::InvalidParam(_) => (StatusCode::BAD_REQUEST, "invalid_camera_control"),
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

async fn post_camera_control(
    State(state): State<Arc<AppState>>,
    Path(name): Path<String>,
    Json(mut body): Json<Value>,
) -> Response {
    // Handle canonical `rotation_deg` FIRST so ALL cameras (v4l2, ov7670, ov2640, esp32, mock)
    // support synced orientation even when they have no hardware sensor controls attached!
    let mut applied_rotation: Option<u16> = None;
    let mut has_remaining_hw_fields = false;

    if let Some(obj) = body.as_object_mut() {
        if let Some(rot_val) = obj.remove("rotation_deg") {
            if !rot_val.is_null() {
                let Some(deg_u64) = rot_val.as_u64() else {
                    return camera_control_error_response(CameraControlError::InvalidParam(
                        format!("rotation_deg must be an unsigned integer 0/90/180/270 (got {rot_val})"),
                    ));
                };
                let Ok(deg) = u16::try_from(deg_u64) else {
                    return camera_control_error_response(CameraControlError::InvalidParam(
                        format!("unsupported rotation_deg {deg_u64} (expected 0, 90, 180, or 270)"),
                    ));
                };
                if let Err(err) = state.cameras.set_rotation_deg(&name, deg) {
                    return camera_control_error_response(err);
                }
                state.persist_camera_orientation(&name, deg);
                applied_rotation = Some(deg);
            }
        }
        has_remaining_hw_fields = obj.keys().any(|k| k != "cmd");
    }

    if let Some(deg) = applied_rotation {
        if !has_remaining_hw_fields {
            return (
                StatusCode::OK,
                Json(CameraControlResponse {
                    ok: true,
                    camera: name,
                    command: CameraControl::SetRotation { rotation_deg: deg },
                    rotation_deg: deg,
                }),
            )
                .into_response();
        }
    }

    let cmd: CameraControl = match serde_json::from_value(body) {
        Ok(c) => c,
        Err(err) => {
            return camera_control_error_response(CameraControlError::InvalidParam(format!(
                "invalid camera control payload: {err}"
            )));
        }
    };

    match state.cameras.send_control(&name, cmd.clone()) {
        Ok(()) => {
            if let CameraControl::SetRotation { rotation_deg } = cmd {
                state.persist_camera_orientation(&name, rotation_deg);
            }
            let rotation_deg = state
                .cameras
                .get(&name)
                .map(|s| s.rotation_deg())
                .unwrap_or(0);
            (
                StatusCode::OK,
                Json(CameraControlResponse {
                    ok: true,
                    camera: name,
                    command: cmd,
                    rotation_deg,
                }),
            )
                .into_response()
        }
        Err(err) => camera_control_error_response(err),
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
                cam_arm: dispatch.cam_arm,
            }),
        )
            .into_response(),
        Err(err) => local_action_error_response(err),
    }
}

fn local_action_error_response(err: LocalActionError) -> Response {
    match err {
        LocalActionError::Safety(err) => safety_error_response(err),
        LocalActionError::CamArmUnavailable(detail) => (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(ErrorBody {
                error: "cam_arm_unavailable".to_string(),
                detail,
                crash: None,
            }),
        )
            .into_response(),
        LocalActionError::Actuator(detail) => (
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

async fn get_cam_arm_status(State(state): State<Arc<AppState>>) -> Json<CamArmStatus> {
    Json(state.cam_arm.status())
}

async fn post_cam_arm_move(
    State(state): State<Arc<AppState>>,
    Json(req): Json<CamArmMoveRequest>,
) -> Response {
    let action = RobotAction::MoveCamArm {
        pan_deg: req.pan_deg,
        pitch_deg: req.pitch_deg,
        speed_deg_s: req.speed_deg_s,
    };
    dispatch_cam_arm_action(&state, &action)
}

async fn post_cam_arm_home(State(state): State<Arc<AppState>>) -> Response {
    let action = RobotAction::MoveCamArm {
        pan_deg: CAM_ARM_HOME_PAN_DEG,
        pitch_deg: CAM_ARM_HOME_PITCH_DEG,
        speed_deg_s: None,
    };
    dispatch_cam_arm_action(&state, &action)
}

async fn post_cam_arm_relax(State(state): State<Arc<AppState>>) -> Response {
    dispatch_cam_arm_action(&state, &RobotAction::RelaxCamArm)
}

fn dispatch_cam_arm_action(state: &AppState, action: &RobotAction) -> Response {
    match state.dispatch_action(action) {
        Ok(dispatch) => (
            StatusCode::OK,
            Json(CamArmResponse {
                ok: true,
                dispatched_us: dispatch.dispatched_us,
                action_count: dispatch.action_count,
                cam_arm: dispatch.cam_arm,
            }),
        )
            .into_response(),
        Err(err) => local_action_error_response(err),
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
