use std::convert::Infallible;
use std::sync::Arc;
use std::time::Instant;

use axum::extract::{DefaultBodyLimit, Path as AxumPath, State};
use axum::http::{HeaderMap, HeaderName, HeaderValue, StatusCode};
use axum::response::sse::{Event, KeepAlive, Sse};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde_json::json;
use tokio::sync::mpsc;
use tokio_stream::wrappers::UnboundedReceiverStream;
use tokio_stream::StreamExt;
use tower_http::cors::{Any, CorsLayer};
use tracing::{error, info, warn};
use uuid::Uuid;

use crate::agy::{unix_now, AgyError, AgyManager};
use crate::images::ImageDecodeError;
use crate::openai::{
    AssistantMessage, ChatCompletionChoice, ChatCompletionChunk, ChatCompletionChunkChoice,
    ChatCompletionRequest, ChatCompletionResponse, ChunkDelta, ModelsListResponse,
    OpenAiErrorEnvelope, StreamToolCall,
};
use crate::prompt::{finalize_output, prepare_prompt_and_images};

/// 64 MiB body limit so multi-camera base64 JPEG frames never trip Axum's 2 MiB default.
const MAX_BODY_BYTES: usize = 64 * 1024 * 1024;

#[derive(Clone)]
pub struct AppState {
    pub agy: Arc<AgyManager>,
}

pub fn build_router(state: AppState) -> Router {
    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_methods(Any)
        .allow_headers(Any);

    Router::new()
        .route("/health", get(health_handler))
        .route("/v1/models", get(list_models_handler))
        .route("/v1/models/{id}", get(get_model_handler))
        .route("/v1/chat/completions", post(chat_completions_handler))
        .layer(DefaultBodyLimit::max(MAX_BODY_BYTES))
        .layer(cors)
        .with_state(state)
}

async fn health_handler(State(state): State<AppState>) -> impl IntoResponse {
    let cfg = state.agy.config();
    let warm_sessions = state.agy.warm_session_count().await;
    let active_requests = state.agy.active_requests();

    Json(json!({
        "status": "ok",
        "agy_bin": cfg.agy_bin,
        "mode": cfg.mode.as_str(),
        "default_model": cfg.default_model,
        "effort": cfg.effort.as_str(),
        "sandbox": cfg.sandbox,
        "warm_sessions": warm_sessions,
        "active_requests": active_requests,
        "image_dir": state.agy.image_root().to_string_lossy(),
    }))
}

async fn list_models_handler(State(state): State<AppState>) -> impl IntoResponse {
    let data = state.agy.list_models().await;
    Json(ModelsListResponse {
        object: "list".to_string(),
        data,
    })
}

async fn get_model_handler(
    State(state): State<AppState>,
    AxumPath(id): AxumPath<String>,
) -> Response {
    let models = state.agy.list_models().await;
    if let Some(model) = models.into_iter().find(|m| m.id == id) {
        Json(model).into_response()
    } else {
        error_response(
            StatusCode::NOT_FOUND,
            format!("model `{id}` not found"),
            "invalid_request_error",
            Some("model_not_found"),
        )
    }
}

async fn chat_completions_handler(
    State(state): State<AppState>,
    Json(req): Json<ChatCompletionRequest>,
) -> Response {
    let t_req_start = Instant::now();

    if req.messages.is_empty() {
        return error_response(
            StatusCode::BAD_REQUEST,
            "`messages` must contain at least one message",
            "invalid_request_error",
            Some("empty_messages"),
        );
    }

    let req_uuid = Uuid::new_v4().simple().to_string();
    let completion_id = format!("chatcmpl-{req_uuid}");
    let created = unix_now();
    let model = state.agy.resolve_model(req.model.as_deref());
    let is_stream = req.is_stream();
    let include_stream_usage = req.include_stream_usage();

    let t_prep = Instant::now();
    let (rendered, extracted) = match prepare_prompt_and_images(
        &req,
        state.agy.image_root(),
        &req_uuid,
        state.agy.config().max_image_bytes,
    ) {
        Ok(pair) => pair,
        Err(err) => {
            let status = match err {
                ImageDecodeError::Io(_) => StatusCode::INTERNAL_SERVER_ERROR,
                _ => StatusCode::BAD_REQUEST,
            };
            return error_response(
                status,
                err.to_string(),
                "invalid_request_error",
                Some("invalid_image"),
            );
        }
    };
    let prep_total_us = t_prep.elapsed().as_micros() as u64;
    let decode_us = extracted.decode_us;
    let image_count = extracted.images.len();

    if is_stream {
        return handle_streaming(
            state,
            completion_id,
            created,
            model,
            rendered,
            extracted,
            include_stream_usage,
            t_req_start,
            prep_total_us,
        );
    }

    // Non-streaming path (`stream: false`).
    let extra_dir = extracted
        .guard
        .has_files()
        .then(|| extracted.guard.dir().to_path_buf());

    let turn_result = state
        .agy
        .execute_turn(
            model.clone(),
            rendered.json_schema.clone(),
            &rendered.prompt,
            extra_dir.as_deref(),
            None,
        )
        .await;

    // Explicitly drop image guard right after `agy` finishes reading frames!
    drop(extracted);

    let turn = match turn_result {
        Ok(t) => t,
        Err(err) => {
            warn!(
                request_id = %completion_id,
                model = %model,
                error = %err,
                "agy chat completion failed"
            );
            return map_agy_error(err);
        }
    };

    let t_post = Instant::now();
    let finalized = finalize_output(
        &rendered,
        &turn.response_text,
        turn.structured_output.as_ref(),
    );
    let post_us = t_post.elapsed().as_micros() as u64;

    let response_body = ChatCompletionResponse {
        id: completion_id.clone(),
        object: "chat.completion".to_string(),
        created,
        model: model.clone(),
        choices: vec![ChatCompletionChoice {
            index: 0,
            message: AssistantMessage {
                role: "assistant".to_string(),
                content: finalized.content,
                tool_calls: finalized.tool_calls,
            },
            finish_reason: finalized.finish_reason,
        }],
        usage: turn.usage,
    };

    let t_ser = Instant::now();
    let json_bytes = match serde_json::to_vec(&response_body) {
        Ok(b) => b,
        Err(err) => {
            return error_response(
                StatusCode::INTERNAL_SERVER_ERROR,
                format!("failed to serialize completion response: {err}"),
                "server_error",
                None,
            );
        }
    };
    let ser_us = t_ser.elapsed().as_micros() as u64;

    let proxy_overhead_us = prep_total_us
        .saturating_add(post_us)
        .saturating_add(ser_us);
    let total_ms = t_req_start.elapsed().as_millis() as u64;

    info!(
        request_id = %completion_id,
        model = %model,
        mode = turn.mode_used,
        reused = turn.session_reused,
        images = image_count,
        decode_us,
        proxy_overhead_us,
        spawn_ms = turn.spawn_ms,
        agy_turn_ms = turn.agy_turn_ms,
        total_ms,
        "chat completion served"
    );

    let mut headers = HeaderMap::new();
    headers.insert(
        axum::http::header::CONTENT_TYPE,
        HeaderValue::from_static("application/json"),
    );
    insert_u64_header(&mut headers, "x-proxy-overhead-us", proxy_overhead_us);
    insert_u64_header(&mut headers, "x-agy-decode-us", decode_us);
    insert_u64_header(&mut headers, "x-agy-turn-ms", turn.agy_turn_ms);
    insert_u64_header(&mut headers, "x-agy-spawn-ms", turn.spawn_ms);
    headers.insert(
        HeaderName::from_static("x-agy-mode"),
        HeaderValue::from_static(turn.mode_used),
    );
    headers.insert(
        HeaderName::from_static("x-agy-session-reused"),
        HeaderValue::from_static(if turn.session_reused { "true" } else { "false" }),
    );

    (StatusCode::OK, headers, json_bytes).into_response()
}

#[allow(clippy::too_many_arguments)]
fn handle_streaming(
    state: AppState,
    completion_id: String,
    created: u64,
    model: String,
    rendered: crate::prompt::RenderedPrompt,
    extracted: crate::images::ExtractedImages,
    include_stream_usage: bool,
    t_req_start: Instant,
    prep_total_us: u64,
) -> Response {
    let decode_us = extracted.decode_us;
    let image_count = extracted.images.len();
    let (sse_tx, sse_rx) = mpsc::unbounded_channel::<Event>();

    tokio::spawn(async move {
        // Keep `extracted` alive inside this task so `/dev/shm` frames stay readable
        // until `agy` finishes (or until the task drops on disconnect).
        let _image_guard = extracted.guard;
        let extra_dir = _image_guard
            .has_files()
            .then(|| _image_guard.dir().to_path_buf());

        // Emit initial assistant role chunk immediately.
        let init_chunk = ChatCompletionChunk {
            id: completion_id.clone(),
            object: "chat.completion.chunk",
            created,
            model: model.clone(),
            choices: vec![ChatCompletionChunkChoice {
                index: 0,
                delta: ChunkDelta {
                    role: Some("assistant"),
                    content: Some(String::new()),
                    tool_calls: None,
                },
                finish_reason: None,
            }],
            usage: None,
        };
        if !send_chunk(&sse_tx, &init_chunk) {
            return;
        }

        let live_deltas = rendered.supports_live_text_deltas();
        let (delta_tx, mut delta_rx) = mpsc::unbounded_channel::<String>();

        let forward_task = if live_deltas {
            let sse_tx_fwd = sse_tx.clone();
            let cid = completion_id.clone();
            let mdl = model.clone();
            Some(tokio::spawn(async move {
                while let Some(delta) = delta_rx.recv().await {
                    let chunk = ChatCompletionChunk {
                        id: cid.clone(),
                        object: "chat.completion.chunk",
                        created,
                        model: mdl.clone(),
                        choices: vec![ChatCompletionChunkChoice {
                            index: 0,
                            delta: ChunkDelta {
                                role: None,
                                content: Some(delta),
                                tool_calls: None,
                            },
                            finish_reason: None,
                        }],
                        usage: None,
                    };
                    if !send_chunk(&sse_tx_fwd, &chunk) {
                        break;
                    }
                }
            }))
        } else {
            drop(delta_rx);
            None
        };

        let turn_res = state
            .agy
            .execute_turn(
                model.clone(),
                rendered.json_schema.clone(),
                &rendered.prompt,
                extra_dir.as_deref(),
                live_deltas.then_some(&delta_tx),
            )
            .await;

        drop(delta_tx);
        if let Some(handle) = forward_task {
            let _ = handle.await;
        }

        match turn_res {
            Ok(turn) => {
                let finalized = finalize_output(
                    &rendered,
                    &turn.response_text,
                    turn.structured_output.as_ref(),
                );

                // If we buffered structured output / tool calls OR if `agy` returned text
                // without emitting incremental `step_update` deltas, emit the payload now.
                if !live_deltas || !turn.emitted_any_delta {
                    if let Some(calls) = finalized.tool_calls {
                        let stream_calls: Vec<StreamToolCall> = calls
                            .into_iter()
                            .enumerate()
                            .map(|(i, c)| StreamToolCall {
                                index: i as u32,
                                id: c.id,
                                kind: "function",
                                function: c.function,
                            })
                            .collect();
                        let chunk = ChatCompletionChunk {
                            id: completion_id.clone(),
                            object: "chat.completion.chunk",
                            created,
                            model: model.clone(),
                            choices: vec![ChatCompletionChunkChoice {
                                index: 0,
                                delta: ChunkDelta {
                                    role: None,
                                    content: None,
                                    tool_calls: Some(stream_calls),
                                },
                                finish_reason: None,
                            }],
                            usage: None,
                        };
                        if !send_chunk(&sse_tx, &chunk) {
                            return;
                        }
                    } else if let Some(text) = finalized.content {
                        if !text.is_empty() {
                            let chunk = ChatCompletionChunk {
                                id: completion_id.clone(),
                                object: "chat.completion.chunk",
                                created,
                                model: model.clone(),
                                choices: vec![ChatCompletionChunkChoice {
                                    index: 0,
                                    delta: ChunkDelta {
                                        role: None,
                                        content: Some(text),
                                        tool_calls: None,
                                    },
                                    finish_reason: None,
                                }],
                                usage: None,
                            };
                            if !send_chunk(&sse_tx, &chunk) {
                                return;
                            }
                        }
                    }
                }

                // Final finish_reason chunk.
                let stop_chunk = ChatCompletionChunk {
                    id: completion_id.clone(),
                    object: "chat.completion.chunk",
                    created,
                    model: model.clone(),
                    choices: vec![ChatCompletionChunkChoice {
                        index: 0,
                        delta: ChunkDelta::default(),
                        finish_reason: Some(finalized.finish_reason),
                    }],
                    usage: None,
                };
                if !send_chunk(&sse_tx, &stop_chunk) {
                    return;
                }

                if include_stream_usage {
                    let usage_chunk = ChatCompletionChunk {
                        id: completion_id.clone(),
                        object: "chat.completion.chunk",
                        created,
                        model: model.clone(),
                        choices: Vec::new(),
                        usage: Some(turn.usage),
                    };
                    let _ = send_chunk(&sse_tx, &usage_chunk);
                }

                let _ = sse_tx.send(Event::default().data("[DONE]"));

                let total_ms = t_req_start.elapsed().as_millis() as u64;
                info!(
                    request_id = %completion_id,
                    model = %model,
                    mode = turn.mode_used,
                    reused = turn.session_reused,
                    stream = true,
                    images = image_count,
                    decode_us,
                    proxy_overhead_us = prep_total_us,
                    spawn_ms = turn.spawn_ms,
                    agy_turn_ms = turn.agy_turn_ms,
                    total_ms,
                    "streaming chat completion served"
                );
            }
            Err(err) => {
                error!(
                    request_id = %completion_id,
                    model = %model,
                    error = %err,
                    "streaming agy chat completion failed"
                );
                let env = OpenAiErrorEnvelope::new(err.to_string(), "upstream_error", None);
                if let Ok(payload) = serde_json::to_string(&env) {
                    let _ = sse_tx.send(Event::default().data(payload));
                }
                let _ = sse_tx.send(Event::default().data("[DONE]"));
            }
        }
    });

    let stream = UnboundedReceiverStream::new(sse_rx).map(Ok::<Event, Infallible>);
    let sse = Sse::new(stream).keep_alive(KeepAlive::default());

    let mut headers = HeaderMap::new();
    insert_u64_header(&mut headers, "x-proxy-overhead-us", prep_total_us);
    insert_u64_header(&mut headers, "x-agy-decode-us", decode_us);
    headers.insert(
        HeaderName::from_static("cache-control"),
        HeaderValue::from_static("no-cache"),
    );

    (headers, sse).into_response()
}

fn send_chunk(tx: &mpsc::UnboundedSender<Event>, chunk: &ChatCompletionChunk) -> bool {
    match serde_json::to_string(chunk) {
        Ok(data) => tx.send(Event::default().data(data)).is_ok(),
        Err(_) => false,
    }
}

fn map_agy_error(err: AgyError) -> Response {
    match &err {
        AgyError::Timeout { .. } => error_response(
            StatusCode::GATEWAY_TIMEOUT,
            err.to_string(),
            "timeout_error",
            Some("upstream_timeout"),
        ),
        AgyError::CliRejected(_) | AgyError::TurnFailed { .. } if err.is_invalid_model() => {
            error_response(
                StatusCode::BAD_REQUEST,
                err.to_string(),
                "invalid_request_error",
                Some("model_not_found"),
            )
        }
        AgyError::CliRejected(_) => error_response(
            StatusCode::BAD_GATEWAY,
            err.to_string(),
            "upstream_error",
            Some("agy_rejected"),
        ),
        AgyError::TurnFailed { .. } => error_response(
            StatusCode::BAD_GATEWAY,
            err.to_string(),
            "upstream_error",
            Some("agy_turn_failed"),
        ),
        AgyError::SpawnIo { .. } => error_response(
            StatusCode::BAD_GATEWAY,
            err.to_string(),
            "upstream_error",
            Some("agy_spawn_failed"),
        ),
        _ => error_response(
            StatusCode::BAD_GATEWAY,
            err.to_string(),
            "upstream_error",
            None,
        ),
    }
}

fn error_response(
    status: StatusCode,
    message: impl Into<String>,
    error_type: &'static str,
    code: Option<&'static str>,
) -> Response {
    let body = OpenAiErrorEnvelope::new(message, error_type, code);
    (status, Json(body)).into_response()
}

fn insert_u64_header(headers: &mut HeaderMap, name: &'static str, value: u64) {
    if let Ok(hv) = HeaderValue::from_str(&value.to_string()) {
        headers.insert(HeaderName::from_static(name), hv);
    }
}
