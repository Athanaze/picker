//! Mission Control WebSocket endpoints:
//! - `GET /ws/cam/{name}`: zero-copy drop-oldest binary `PKJF` JPEG camera stream
//! - `GET /ws/telemetry`: ~15 Hz multiplexed JSON snapshot push + instant wakeup on E-STOP change

use std::sync::Arc;
use std::time::Duration;

use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::Json;
use bytes::Bytes;
use picker_cam::LatestFrameSlot;
use picker_core::CapturedFrame;
use tokio::time::MissedTickBehavior;

use crate::api::ErrorBody;
use crate::state::AppState;

/// Telemetry push period (`66 ms` ~= `15.15 Hz`).
const TELEMETRY_PUSH_PERIOD: Duration = Duration::from_millis(66);

/// `GET /ws/cam/{name}` — upgrades to a drop-oldest binary `PKJF` JPEG WebSocket stream.
pub async fn ws_camera(
    ws: WebSocketUpgrade,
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

    ws.on_upgrade(move |socket| handle_camera_ws(socket, slot))
}

async fn handle_camera_ws(mut socket: WebSocket, slot: Arc<LatestFrameSlot>) {
    let mut rx = slot.subscribe();
    let mut last_sent_seq: Option<u64> = None;

    // Immediately deliver the latest cached frame on connect if available.
    if let Some(frame) = slot.latest() {
        let _ = rx.borrow_and_update();
        last_sent_seq = Some(frame.seq);
        if send_cam_frame(&mut socket, &slot, &frame).await.is_err() {
            return;
        }
    }

    loop {
        tokio::select! {
            changed = rx.changed() => {
                if changed.is_err() {
                    break;
                }
                // Clone only the lightweight `CapturedFrame` (`Arc<Vec<u8>>` refcount bump)
                // and drop the watch read guard immediately before awaiting socket I/O so slow
                // clients NEVER stall producers or queue stale frames.
                let maybe_frame = rx.borrow_and_update().clone();
                if let Some(frame) = maybe_frame {
                    if last_sent_seq == Some(frame.seq) {
                        continue;
                    }
                    last_sent_seq = Some(frame.seq);
                    if send_cam_frame(&mut socket, &slot, &frame).await.is_err() {
                        break;
                    }
                }
            }
            incoming = socket.recv() => {
                match incoming {
                    Some(Ok(Message::Close(_))) | None | Some(Err(_)) => break,
                    Some(Ok(_)) => {}
                }
            }
        }
    }
}

async fn send_cam_frame(
    socket: &mut WebSocket,
    slot: &LatestFrameSlot,
    frame: &CapturedFrame,
) -> Result<(), axum::Error> {
    let stats = slot.stats();
    let seq = (frame.seq & 0xFFFF_FFFF) as u32;
    let width = frame.width.min(u16::MAX as u32) as u16;
    let height = frame.height.min(u16::MAX as u32) as u16;
    let wire_ms = stats.wire_ms;
    let fps_x10 = (stats.fps.clamp(0.0, 6553.0) * 10.0).round() as u16;

    let packet = picker_ui::encode_ws_cam_frame(
        seq,
        frame.capture_us,
        width,
        height,
        wire_ms,
        fps_x10,
        frame.jpeg.as_slice(),
    );
    socket.send(Message::Binary(Bytes::from(packet))).await
}

/// `GET /ws/telemetry` — upgrades to a ~15 Hz JSON telemetry stream with instant wakeup
/// on every E-STOP latch or clear transition.
pub async fn ws_telemetry(
    ws: WebSocketUpgrade,
    State(state): State<Arc<AppState>>,
) -> Response {
    ws.on_upgrade(move |socket| handle_telemetry_ws(socket, state))
}

async fn handle_telemetry_ws(mut socket: WebSocket, state: Arc<AppState>) {
    let mut estop_rx = state.subscribe_estop_events();
    let _ = *estop_rx.borrow_and_update();

    // Send frame 0 immediately on connect so Mission Control populates without waiting 66 ms.
    if send_telemetry_snapshot(&mut socket, &state).await.is_err() {
        return;
    }

    let mut ticker = tokio::time::interval(TELEMETRY_PUSH_PERIOD);
    ticker.set_missed_tick_behavior(MissedTickBehavior::Skip);
    // Consume the immediate t=0 interval tick since we already pushed the initial snapshot.
    ticker.tick().await;

    loop {
        tokio::select! {
            _ = ticker.tick() => {
                if send_telemetry_snapshot(&mut socket, &state).await.is_err() {
                    break;
                }
            }
            changed = estop_rx.changed() => {
                if changed.is_err() {
                    break;
                }
                let _ = *estop_rx.borrow_and_update();
                if send_telemetry_snapshot(&mut socket, &state).await.is_err() {
                    break;
                }
            }
            incoming = socket.recv() => {
                match incoming {
                    Some(Ok(Message::Close(_))) | None | Some(Err(_)) => break,
                    Some(Ok(_)) => {}
                }
            }
        }
    }
}

async fn send_telemetry_snapshot(
    socket: &mut WebSocket,
    state: &AppState,
) -> Result<(), axum::Error> {
    let snap = state.telemetry_snapshot();
    match serde_json::to_string(&snap) {
        Ok(json) => socket.send(Message::Text(json.into())).await,
        Err(_) => Ok(()),
    }
}
