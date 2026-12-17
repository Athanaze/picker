//! End-to-end integration tests for `picker-server` HTTP API, `< 1 ms` crash E-STOP -> HTTP 423,
//! human E-STOP clear, live MJPEG streaming, and OpenAI closed-loop agent runner (local + remote-Pi).

use std::sync::Arc;
use std::time::Duration;

use axum::routing::post;
use axum::{Json, Router};
use base64::Engine;
use futures_util::StreamExt;
use picker_cam::{
    build_asymmetric_test_jpeg, parse_jpeg_dimensions, CameraControl, LatestFrameSlot,
    MjpegStreamParser, TRANSPORT_V4L2,
};
use picker_core::{
    monotonic_us, ArmPreset, CamArmStatus, CapturedFrame, RobotAction, SO101_DEFAULT_UPRIGHT_TICKS,
};
use picker_pcb::CrashKind;
use picker_safety::DEFAULT_CLEAR_TOKEN;
use picker_server::api::{
    ActionResponse, CamArmResponse, EstopResponse, HealthResponse, StateResponse,
};
use picker_server::{
    build_router, run_agent_loop, AgentLoopConfig, AgentStatus, AgentStepResponse, AppState,
};
use serde_json::{json, Value};
use tokio_tungstenite::tungstenite::Message as WsMessage;

async fn spawn_test_server() -> (String, Arc<AppState>) {
    let state = AppState::new_mock(DEFAULT_CLEAR_TOKEN).expect("mock state");
    let app = build_router(Arc::clone(&state));
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });
    (format!("http://{addr}"), state)
}

#[tokio::test]
async fn end_to_end_http_api_all_crash_modes_lock_423_and_human_clear() {
    let (base, _state) = spawn_test_server().await;
    let client = reqwest::Client::new();

    // 1. GET /health & GET /state
    let health: HealthResponse = client
        .get(format!("{base}/health"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(health.status, "ok");
    assert!(!health.estop_latched);
    assert!(health.pcb_online);
    assert_eq!(health.cameras_count, 2);

    let st: StateResponse = client
        .get(format!("{base}/state"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(st.pcb.is_some());
    assert!(!st.safety.estop_latched);
    assert_eq!(st.cameras.len(), 2);

    // 2. GET /cameras/cam0/latest.jpg returns valid JPEG
    let jpg_resp = client
        .get(format!("{base}/cameras/cam0/latest.jpg"))
        .send()
        .await
        .unwrap();
    assert_eq!(jpg_resp.status().as_u16(), 200);
    assert_eq!(
        jpg_resp
            .headers()
            .get("content-type")
            .unwrap()
            .to_str()
            .unwrap(),
        "image/jpeg"
    );
    let jpg = jpg_resp.bytes().await.unwrap();
    assert!(jpg.len() > 64);
    assert_eq!(&jpg[0..2], &[0xFF, 0xD8]);
    assert_eq!(&jpg[jpg.len() - 2..], &[0xFF, 0xD9]);

    // 3. POST /action succeeds while nominal
    let act = RobotAction::MoveArmDelta {
        delta_rad: [0.05, -0.02, 0.0, 0.0, 0.0, 0.0],
        speed_fraction: 0.3,
    };
    let act_resp = client
        .post(format!("{base}/action"))
        .json(&act)
        .send()
        .await
        .unwrap();
    assert_eq!(act_resp.status().as_u16(), 200);

    // 4. Test EVERY crash mode over HTTP -> < 1 ms E-STOP -> 423 Locked -> human clear!
    let modes = [
        ("hardware_int1", CrashKind::HardwareInt1),
        ("accel_spike", CrashKind::AccelSpike { g: 5.2 }),
        (
            "mic_impact",
            CrashKind::MicImpact {
                rms_lsb: 600,
                band_rms: 420,
            },
        ),
        (
            "fsr_over_force",
            CrashKind::FsrOverForce {
                finger: 1,
                force_mn: 16_000,
            },
        ),
        ("fsr_short", CrashKind::FsrShortCircuit { short_mask: 0x02 }),
        ("stale_dropout", CrashKind::StaleDropout),
    ];

    for (label, kind) in modes {
        // Ensure a few clean nominal frames exist before acoustic/jerk baseline tests
        tokio::time::sleep(std::time::Duration::from_millis(12)).await;

        let crash_resp: EstopResponse = client
            .post(format!("{base}/mock/crash"))
            .json(&kind)
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        assert!(crash_resp.estop_latched, "mode {label} did not latch E-STOP");
        let crash = crash_resp.crash.expect("crash event recorded");
        assert!(
            crash.latency_us < 1_000,
            "mode {label} latency {} us >= 1000 us",
            crash.latency_us
        );
        println!("HTTP /mock/crash [{label}] -> E-STOP latency: {} us", crash.latency_us);

        // ALL subsequent LLM actions MUST return HTTP 423 Locked!
        for blocked_act in [
            act.clone(),
            RobotAction::SetHand {
                joints_rad: [0.1; 8],
                speed_fraction: 0.3,
            },
            RobotAction::Stop,
            RobotAction::Wait { duration_ms: 50 },
        ] {
            let locked = client
                .post(format!("{base}/action"))
                .json(&blocked_act)
                .send()
                .await
                .unwrap();
            assert_eq!(
                locked.status().as_u16(),
                423,
                "mode {label}: expected HTTP 423 Locked for {:?}",
                blocked_act
            );
        }

        // Wrong human confirm token -> HTTP 403 Forbidden, still locked!
        let bad_clear = client
            .post(format!("{base}/estop/clear"))
            .json(&json!({ "confirm_token": "LLM_OVERRIDE_TRY" }))
            .send()
            .await
            .unwrap();
        assert_eq!(bad_clear.status().as_u16(), 403);

        // Valid human confirm token -> HTTP 200 OK!
        let ok_clear = client
            .post(format!("{base}/estop/clear"))
            .json(&json!({ "confirm_token": DEFAULT_CLEAR_TOKEN }))
            .send()
            .await
            .unwrap();
        assert_eq!(ok_clear.status().as_u16(), 200);

        let act_after = client
            .post(format!("{base}/action"))
            .json(&act)
            .send()
            .await
            .unwrap();
        assert_eq!(act_after.status().as_u16(), 200);
    }

    // 5. Manual operator E-STOP (`POST /estop`) also locks with 423
    let manual: EstopResponse = client
        .post(format!("{base}/estop"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(manual.estop_latched);
    assert!(manual.crash.unwrap().latency_us < 1_000);
    let locked = client
        .post(format!("{base}/action"))
        .json(&act)
        .send()
        .await
        .unwrap();
    assert_eq!(locked.status().as_u16(), 423);
}

#[tokio::test]
async fn live_mjpeg_stream_endpoint_delivers_valid_multipart_jpegs() {
    let (base, _state) = spawn_test_server().await;
    let client = reqwest::Client::new();

    let resp = client
        .get(format!("{base}/cameras/cam0/stream.mjpg"))
        .send()
        .await
        .unwrap();
    assert_eq!(resp.status().as_u16(), 200);
    let ct = resp
        .headers()
        .get("content-type")
        .unwrap()
        .to_str()
        .unwrap();
    assert!(ct.starts_with("multipart/x-mixed-replace"));

    let mut parser = MjpegStreamParser::new();
    let mut frames = Vec::new();
    let mut stream = resp.bytes_stream();
    while let Some(chunk) = tokio::time::timeout(std::time::Duration::from_secs(2), stream.next())
        .await
        .expect("timed out waiting for MJPEG frames")
    {
        let bytes = chunk.unwrap();
        parser.feed(&bytes, |jpeg| frames.push(jpeg));
        if frames.len() >= 2 {
            break;
        }
    }
    assert!(frames.len() >= 2);
    assert_eq!(&frames[0][0..2], &[0xFF, 0xD8]);
    assert_eq!(&frames[0][frames[0].len() - 2..], &[0xFF, 0xD9]);
    assert_ne!(frames[0], frames[1]);
}

#[tokio::test]
async fn openai_closed_loop_local_and_remote_pi_respect_estop_423() {
    let (pi_base, state) = spawn_test_server().await;

    // Spin up a minimal mock OpenAI `/v1/chat/completions` server verifying multimodal payload.
    let mock_openai = Router::new().route(
        "/v1/chat/completions",
        post(|Json(body): Json<Value>| async move {
            let user_msg = &body["messages"][1]["content"];
            let arr = user_msg.as_array().expect("multimodal content array");
            let has_jpeg = arr.iter().any(|item| {
                item["type"] == "image_url"
                    && item["image_url"]["url"]
                        .as_str()
                        .map(|s| s.starts_with("data:image/jpeg;base64,"))
                        .unwrap_or(false)
            });
            assert!(has_jpeg, "OpenAI request missing base64 JPEG camera frame");

            Json(json!({
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "choices": [{
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": "{\"type\":\"move_arm_delta\",\"delta_rad\":[0.02,0,0,0,0,0],\"speed_fraction\":0.25}"
                    },
                    "finish_reason": "stop"
                }]
            }))
        }),
    );
    let llm_listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let llm_addr = llm_listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(llm_listener, mock_openai).await.unwrap();
    });

    // 1. Local built-in closed-loop mode succeeds while nominal
    let mut local_cfg = AgentLoopConfig::new(format!("http://{llm_addr}/v1"), "mock-fast-vlm");
    local_cfg.loop_hz = 20.0;
    local_cfg.max_steps = Some(1);
    let out_local = run_agent_loop(local_cfg.clone(), Some(Arc::clone(&state)))
        .await
        .unwrap();
    assert_eq!(out_local.len(), 1);
    assert_eq!(out_local[0].status_code, 200);
    assert!(!out_local[0].estop_blocked);

    // 2. Remote-Pi mode succeeds while nominal
    let mut remote_cfg = AgentLoopConfig::new(format!("http://{llm_addr}/v1"), "mock-fast-vlm");
    remote_cfg.remote_pi = Some(pi_base.clone());
    remote_cfg.loop_hz = 20.0;
    remote_cfg.max_steps = Some(1);
    let out_remote = run_agent_loop(remote_cfg.clone(), None).await.unwrap();
    assert_eq!(out_remote.len(), 1);
    assert_eq!(out_remote[0].status_code, 200);
    assert!(!out_remote[0].estop_blocked);

    // 3. Inject an acoustic crash spike -> BOTH local and remote-Pi agent loops are blocked with 423!
    state
        .mock_pcb
        .as_ref()
        .unwrap()
        .inject_crash(CrashKind::MicImpact {
            rms_lsb: 650,
            band_rms: 480,
        });
    assert!(state.safety.is_latched());

    let out_local_locked = run_agent_loop(local_cfg, Some(Arc::clone(&state)))
        .await
        .unwrap();
    assert_eq!(out_local_locked[0].status_code, 423);
    assert!(out_local_locked[0].estop_blocked);

    let out_remote_locked = run_agent_loop(remote_cfg, None).await.unwrap();
    assert_eq!(out_remote_locked[0].status_code, 423);
    assert!(out_remote_locked[0].estop_blocked);
}

#[tokio::test]
async fn mission_control_ui_routes_serve_embedded_assets() {
    let (base, _state) = spawn_test_server().await;
    let client = reqwest::Client::new();

    let index = client.get(format!("{base}/")).send().await.unwrap();
    assert_eq!(index.status().as_u16(), 200);
    let ct = index
        .headers()
        .get("content-type")
        .unwrap()
        .to_str()
        .unwrap();
    assert!(ct.starts_with("text/html"), "unexpected content-type: {ct}");
    let html = index.text().await.unwrap();
    assert!(html.contains("/ui/app.js"));

    let app_js = client.get(format!("{base}/ui/app.js")).send().await.unwrap();
    assert_eq!(app_js.status().as_u16(), 200);
    let js_ct = app_js
        .headers()
        .get("content-type")
        .unwrap()
        .to_str()
        .unwrap();
    assert!(
        js_ct.starts_with("application/javascript"),
        "unexpected content-type: {js_ct}"
    );
    let js_body = app_js.text().await.unwrap();
    assert!(!js_body.is_empty());
}

#[tokio::test]
async fn ws_camera_delivers_pkjf_header_and_valid_jpeg_frames() {
    let (base, _state) = spawn_test_server().await;
    let ws_url = format!("{}/ws/cam/cam0", base.replacen("http://", "ws://", 1));

    let (mut ws, _resp) = tokio_tungstenite::connect_async(&ws_url)
        .await
        .expect("connect /ws/cam/cam0");

    let mut received = Vec::new();
    for _ in 0..2 {
        let msg = tokio::time::timeout(Duration::from_secs(2), ws.next())
            .await
            .expect("timed out waiting for PKJF frame")
            .expect("stream ended")
            .expect("ws read error");

        let WsMessage::Binary(bin) = msg else {
            panic!("expected binary PKJF message, got {msg:?}");
        };
        assert!(bin.len() > picker_ui::CAM_FRAME_HEADER_LEN);
        assert_eq!(&bin[0..4], &picker_ui::CAM_FRAME_MAGIC);

        let (hdr, jpeg) =
            picker_ui::decode_ws_cam_frame(&bin).expect("valid 24-byte PKJF header");
        assert!(hdr.width > 0 && hdr.height > 0);
        assert!(jpeg.len() > 64);
        assert_eq!(&jpeg[0..2], &[0xFF, 0xD8]);
        assert_eq!(&jpeg[jpeg.len() - 2..], &[0xFF, 0xD9]);
        received.push((hdr, jpeg.to_vec()));
    }

    assert!(received[1].0.seq > received[0].0.seq);
    let _ = ws.close(None).await;

    // Missing camera must fail cleanly with HTTP 404 before WebSocket upgrade.
    let missing_ws_url = format!(
        "{}/ws/cam/nonexistent",
        base.replacen("http://", "ws://", 1)
    );
    match tokio_tungstenite::connect_async(&missing_ws_url).await {
        Err(tokio_tungstenite::tungstenite::Error::Http(resp)) => {
            assert_eq!(resp.status().as_u16(), 404);
        }
        other => panic!("expected HTTP 404 WebSocket rejection for missing camera, got {other:?}"),
    }
}

#[tokio::test]
async fn ws_telemetry_delivers_full_snapshot_and_wakes_instantly_on_estop() {
    let (base, _state) = spawn_test_server().await;
    let ws_url = format!("{}/ws/telemetry", base.replacen("http://", "ws://", 1));
    let client = reqwest::Client::new();

    let (mut ws, _resp) = tokio_tungstenite::connect_async(&ws_url)
        .await
        .expect("connect /ws/telemetry");

    // 1. Initial frame arrives immediately with full Mission Control schema.
    let first_msg = tokio::time::timeout(Duration::from_secs(2), ws.next())
        .await
        .expect("timed out waiting for initial telemetry")
        .expect("stream ended")
        .expect("ws read error");
    let WsMessage::Text(first_text) = first_msg else {
        panic!("expected text telemetry JSON");
    };
    let snap: Value = serde_json::from_str(&first_text).expect("valid telemetry JSON");

    assert_eq!(snap["mode"], "mock");
    assert_eq!(snap["estop"]["latched"], false);
    assert!(snap["cameras"].as_array().unwrap().len() >= 2);
    let joints = snap["arm_hand"]["arm_joints"]
        .as_array()
        .expect("arm_hand.arm_joints array");
    assert_eq!(joints.len(), 6);
    assert_eq!(snap["arm_hand"]["arm_connected"], true);
    assert!(snap["pcb"].is_object());
    assert!(snap["sys"]["hostname"].is_string());
    assert!(snap["sys"]["ram_total_mb"].as_f64().unwrap() > 0.0);
    assert!(snap["agent"].is_object());
    assert_eq!(snap["agent"]["running"], false);

    // 2. Trigger E-STOP -> WS must wake up and push latched=true with reason.
    let estop_resp = client
        .post(format!("{base}/estop"))
        .send()
        .await
        .unwrap();
    assert_eq!(estop_resp.status().as_u16(), 200);

    let mut saw_latched = false;
    let deadline = tokio::time::Instant::now() + Duration::from_secs(1);
    while tokio::time::Instant::now() < deadline {
        if let Ok(Some(Ok(WsMessage::Text(txt)))) =
            tokio::time::timeout(Duration::from_millis(250), ws.next()).await
        {
            let v: Value = serde_json::from_str(&txt).unwrap();
            if v["estop"]["latched"] == true {
                assert!(v["estop"]["reason"].is_object());
                assert!(v["estop"]["crash_count"].as_u64().unwrap() >= 1);
                saw_latched = true;
                break;
            }
        }
    }
    assert!(saw_latched, "WS /ws/telemetry did not report E-STOP latch");
    let _ = ws.close(None).await;
}

#[tokio::test]
async fn mission_control_arm_actions_succeed_nominally_and_lock_423_after_crash() {
    let (base, _state) = spawn_test_server().await;
    let client = reqwest::Client::new();

    // 1. MoveArmTicks
    let move_ticks = RobotAction::MoveArmTicks {
        ticks: [Some(2100), None, Some(1950), None, None, None],
        speed: Some(220),
        torque_limit: Some(480),
    };
    let r1 = client
        .post(format!("{base}/action"))
        .json(&move_ticks)
        .send()
        .await
        .unwrap();
    assert_eq!(r1.status().as_u16(), 200);
    let body1: ActionResponse = r1.json().await.unwrap();
    assert!(body1.ok);
    assert_eq!(body1.arm_hand.arm_joints[0].pos_ticks, 2100);
    assert_eq!(body1.arm_hand.arm_joints[2].pos_ticks, 1950);

    // 2. SetArmTorque (false -> true)
    let torque_off = RobotAction::SetArmTorque { enabled: false };
    let r2 = client
        .post(format!("{base}/action"))
        .json(&torque_off)
        .send()
        .await
        .unwrap();
    assert_eq!(r2.status().as_u16(), 200);
    let body2: ActionResponse = r2.json().await.unwrap();
    assert!(!body2.arm_hand.arm_torque_enabled);

    let torque_on = RobotAction::SetArmTorque { enabled: true };
    let r3 = client
        .post(format!("{base}/action"))
        .json(&torque_on)
        .send()
        .await
        .unwrap();
    assert_eq!(r3.status().as_u16(), 200);
    let body3: ActionResponse = r3.json().await.unwrap();
    assert!(body3.arm_hand.arm_torque_enabled);

    // 3. GoPreset (upright)
    let go_upright = RobotAction::GoPreset {
        preset: ArmPreset::Upright,
    };
    let r4 = client
        .post(format!("{base}/action"))
        .json(&go_upright)
        .send()
        .await
        .unwrap();
    assert_eq!(r4.status().as_u16(), 200);
    let body4: ActionResponse = r4.json().await.unwrap();
    for (idx, expected) in SO101_DEFAULT_UPRIGHT_TICKS.iter().enumerate() {
        assert_eq!(body4.arm_hand.arm_joints[idx].pos_ticks, *expected);
    }

    // 4. Simulate PCB crash -> ALL 3 new arm actions MUST return HTTP 423 Locked!
    let crash_resp: EstopResponse = client
        .post(format!("{base}/mock/crash"))
        .json(&CrashKind::HardwareInt1)
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(crash_resp.estop_latched);

    for blocked in [move_ticks, torque_off, go_upright] {
        let resp = client
            .post(format!("{base}/action"))
            .json(&blocked)
            .send()
            .await
            .unwrap();
        assert_eq!(
            resp.status().as_u16(),
            423,
            "expected HTTP 423 Locked after crash for {blocked:?}"
        );
    }
}

#[tokio::test]
async fn camera_control_and_agent_controller_rest_endpoints_work_end_to_end() {
    let (base, state) = spawn_test_server().await;
    let client = reqwest::Client::new();

    // 1. Camera control endpoint: attach control channel to cam0 (like SerialOv2640Handle)
    let cam0 = state.cameras.get("cam0").expect("cam0 registered");
    let ctrl_rx = cam0.attach_control_channel(8);

    for (payload, expected) in [
        (
            json!({ "res": "VGA" }),
            CameraControl::SetRes {
                res: "VGA".to_string(),
            },
        ),
        (json!({ "qual": 12 }), CameraControl::SetQual { qual: 12 }),
        (json!({ "flash": true }), CameraControl::SetFlash { on: true }),
    ] {
        let resp = client
            .post(format!("{base}/cameras/cam0/control"))
            .json(&payload)
            .send()
            .await
            .unwrap();
        assert_eq!(resp.status().as_u16(), 200);
        let received = ctrl_rx.try_recv().expect("control command delivered");
        assert_eq!(received, expected);
    }

    // Invalid param -> 400; uncontrollable cam1 -> 400; unknown cam -> 404
    let bad_qual = client
        .post(format!("{base}/cameras/cam0/control"))
        .json(&json!({ "qual": 99 }))
        .send()
        .await
        .unwrap();
    assert_eq!(bad_qual.status().as_u16(), 400);

    let unsupported = client
        .post(format!("{base}/cameras/cam1/control"))
        .json(&json!({ "res": "VGA" }))
        .send()
        .await
        .unwrap();
    assert_eq!(unsupported.status().as_u16(), 400);

    let missing_cam = client
        .post(format!("{base}/cameras/missing_cam/control"))
        .json(&json!({ "res": "VGA" }))
        .send()
        .await
        .unwrap();
    assert_eq!(missing_cam.status().as_u16(), 404);

    // 2. Spin up local mock OpenAI HTTP server for POST /agent/config + POST /agent/step
    let mock_openai = Router::new().route(
        "/v1/chat/completions",
        post(|Json(body): Json<Value>| async move {
            let arr = body["messages"][1]["content"]
                .as_array()
                .expect("multimodal content array");
            let has_jpeg = arr.iter().any(|item| {
                item["type"] == "image_url"
                    && item["image_url"]["url"]
                        .as_str()
                        .map(|s| s.starts_with("data:image/jpeg;base64,"))
                        .unwrap_or(false)
            });
            assert!(has_jpeg, "OpenAI request missing base64 JPEG camera frame");

            Json(json!({
                "id": "chatcmpl-mc-test",
                "object": "chat.completion",
                "choices": [{
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": "{\"type\":\"move_arm_ticks\",\"ticks\":[2060,null,null,null,null,null],\"speed\":200,\"torque_limit\":450}"
                    },
                    "finish_reason": "stop"
                }]
            }))
        }),
    );
    let llm_listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let llm_addr = llm_listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(llm_listener, mock_openai).await.unwrap();
    });

    // Configure AgentController (idle)
    let cfg_resp = client
        .post(format!("{base}/agent/config"))
        .json(&json!({
            "endpoint": format!("http://{llm_addr}/v1"),
            "model": "mock-mc-vlm",
            "loop_hz": 10.0,
            "running": false
        }))
        .send()
        .await
        .unwrap();
    assert_eq!(cfg_resp.status().as_u16(), 200);
    let cfg_status: AgentStatus = cfg_resp.json().await.unwrap();
    assert_eq!(cfg_status.model, "mock-mc-vlm");
    assert!(!cfg_status.running);

    // Execute ONE live step while nominal
    let step_resp = client
        .post(format!("{base}/agent/step"))
        .json(&json!({}))
        .send()
        .await
        .unwrap();
    assert_eq!(step_resp.status().as_u16(), 200);
    let step_body: AgentStepResponse = step_resp.json().await.unwrap();
    assert!(step_body.ok);
    assert_eq!(step_body.outcome.step, 1);
    assert_eq!(step_body.outcome.status_code, 200);
    assert!(!step_body.outcome.estop_blocked);
    assert_eq!(step_body.status.ticks, 1);
    assert_eq!(step_body.status.history.len(), 1);
    assert!(step_body.status.last_llm_latency_us.is_some());
    assert!(step_body.status.last_error.is_none());

    // Simulate PCB crash -> POST /agent/step MUST report estop_blocked=true & status_code=423!
    let crash: EstopResponse = client
        .post(format!("{base}/mock/crash"))
        .json(&CrashKind::AccelSpike { g: 5.5 })
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(crash.estop_latched);

    let blocked_step: AgentStepResponse = client
        .post(format!("{base}/agent/step"))
        .json(&json!({}))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(blocked_step.outcome.estop_blocked);
    assert_eq!(blocked_step.outcome.status_code, 423);
    assert_eq!(blocked_step.status.estop_blocked_count, 1);
    assert_eq!(blocked_step.status.ticks, 2);

    // Clear E-STOP, toggle background loop ON -> observe ticks advance -> toggle OFF cleanly.
    let clear_resp = client
        .post(format!("{base}/estop/clear"))
        .json(&json!({ "confirm_token": DEFAULT_CLEAR_TOKEN }))
        .send()
        .await
        .unwrap();
    assert_eq!(clear_resp.status().as_u16(), 200);

    let start_loop: AgentStatus = client
        .post(format!("{base}/agent/config"))
        .json(&json!({ "running": true, "loop_hz": 20.0 }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(start_loop.running);

    let mut ticked = false;
    for _ in 0..30 {
        tokio::time::sleep(Duration::from_millis(25)).await;
        let st = state.agent.status();
        if st.ticks >= 4 {
            ticked = true;
            break;
        }
    }
    assert!(ticked, "background agent loop did not advance ticks");

    let stop_loop: AgentStatus = client
        .post(format!("{base}/agent/config"))
        .json(&json!({ "running": false }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(!stop_loop.running);
}

#[tokio::test]
async fn unified_camera_rotation_persists_rotates_snapshots_and_delivers_oriented_frames_to_llm() {
    let (base, state) = spawn_test_server().await;
    let client = reqwest::Client::new();

    // Register a mock V4L2 camera with NO hardware sensor controls and a real 64x32 JPEG frame.
    let v4l2_slot = LatestFrameSlot::with_transport(
        "webcam",
        "/dev/picker-webcam",
        TRANSPORT_V4L2,
        64,
        32,
    );
    let raw_jpg = build_asymmetric_test_jpeg(64, 32);
    v4l2_slot.publish(CapturedFrame {
        jpeg: Arc::new(raw_jpg.clone()),
        seq: 1,
        capture_us: monotonic_us(),
        width: 64,
        height: 32,
    });
    state.cameras.register(Arc::clone(&v4l2_slot));

    // Configure temporary persistence file path on AppState.
    let persist_path = std::env::temp_dir().join(format!(
        "picker_test_orientations_{}_{}.json",
        std::process::id(),
        monotonic_us()
    ));
    state.set_camera_orientations_path(Some(persist_path.clone()));

    // 1. POST /cameras/webcam/control {"rotation_deg": 90} succeeds even with NO hardware controls!
    let rot_resp = client
        .post(format!("{base}/cameras/webcam/control"))
        .json(&json!({ "rotation_deg": 90 }))
        .send()
        .await
        .unwrap();
    assert_eq!(rot_resp.status().as_u16(), 200);
    let rot_json: Value = rot_resp.json().await.unwrap();
    assert_eq!(rot_json["ok"], true);
    assert_eq!(rot_json["rotation_deg"], 90);

    // Invalid rotation angle rejected with HTTP 400.
    let bad_rot = client
        .post(format!("{base}/cameras/webcam/control"))
        .json(&json!({ "rotation_deg": 45 }))
        .send()
        .await
        .unwrap();
    assert_eq!(bad_rot.status().as_u16(), 400);

    // 2. GET /cameras and GET /state report rotation_deg == 90.
    let cams: Value = client
        .get(format!("{base}/cameras"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    let webcam_info = cams
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["stats"]["name"] == "webcam")
        .expect("webcam listed");
    assert_eq!(webcam_info["stats"]["rotation_deg"], 90);
    assert_eq!(webcam_info["snapshot_url"], "/cameras/webcam/snapshot.jpg");

    // 3. GET /cameras/webcam/snapshot.jpg returns rotated 32x64 JPEG; ?raw=1 returns 64x32 raw!
    let snap_resp = client
        .get(format!("{base}/cameras/webcam/snapshot.jpg"))
        .send()
        .await
        .unwrap();
    assert_eq!(snap_resp.status().as_u16(), 200);
    assert_eq!(
        snap_resp
            .headers()
            .get("x-rotation-deg")
            .unwrap()
            .to_str()
            .unwrap(),
        "90"
    );
    let snap_bytes = snap_resp.bytes().await.unwrap();
    assert_eq!(parse_jpeg_dimensions(&snap_bytes), Some((32, 64)));

    let raw_resp = client
        .get(format!("{base}/cameras/webcam/snapshot.jpg?raw=1"))
        .send()
        .await
        .unwrap();
    assert_eq!(raw_resp.status().as_u16(), 200);
    assert_eq!(
        raw_resp
            .headers()
            .get("x-rotation-deg")
            .unwrap()
            .to_str()
            .unwrap(),
        "0"
    );
    let raw_bytes = raw_resp.bytes().await.unwrap();
    assert_eq!(raw_bytes.as_ref(), raw_jpg.as_slice());
    assert_eq!(parse_jpeg_dimensions(&raw_bytes), Some((64, 32)));

    // 4. Persistence file written atomically and reloads into a fresh AppState!
    let persisted_raw = std::fs::read_to_string(&persist_path).expect("persisted JSON exists");
    let persisted_json: Value = serde_json::from_str(&persisted_raw).unwrap();
    assert_eq!(persisted_json["webcam"], 90);

    let state2 = AppState::new_mock(DEFAULT_CLEAR_TOKEN).unwrap();
    let v4l2_slot2 = LatestFrameSlot::with_transport(
        "webcam",
        "/dev/picker-webcam",
        TRANSPORT_V4L2,
        64,
        32,
    );
    state2.cameras.register(Arc::clone(&v4l2_slot2));
    state2.set_camera_orientations_path(Some(persist_path.clone()));
    assert_eq!(v4l2_slot2.rotation_deg(), 90);

    // 5. LLM harness (`POST /agent/step`) delivers actual rotated 32x64 JPEG pixels + rotation_deg!
    let saw_rotated_webcam = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let saw_flag = Arc::clone(&saw_rotated_webcam);
    let mock_openai = Router::new().route(
        "/v1/chat/completions",
        post(move |Json(body): Json<Value>| {
            let saw_flag = Arc::clone(&saw_flag);
            async move {
                let arr = body["messages"][1]["content"]
                    .as_array()
                    .expect("multimodal content array");
                // Verify telemetry text mentions rotation_deg: 90 and webcam image has 32x64 dimensions!
                let telemetry_text = arr[0]["text"].as_str().unwrap_or("");
                assert!(
                    telemetry_text.contains("\"rotation_deg\":90"),
                    "telemetry JSON missing rotation_deg=90: {telemetry_text}"
                );
                for pair in arr.windows(2) {
                    if let Some(lbl) = pair[0]["text"].as_str() {
                        if lbl.contains("Camera frame: webcam") {
                            assert!(lbl.contains("32x64") && lbl.contains("rotation_deg=90"));
                            let data_url = pair[1]["image_url"]["url"].as_str().unwrap();
                            let b64 = data_url.strip_prefix("data:image/jpeg;base64,").unwrap();
                            let decoded = base64::engine::general_purpose::STANDARD
                                .decode(b64)
                                .unwrap();
                            assert_eq!(parse_jpeg_dimensions(&decoded), Some((32, 64)));
                            saw_flag.store(true, std::sync::atomic::Ordering::Release);
                        }
                    }
                }
                Json(json!({
                    "id": "chatcmpl-orient-test",
                    "object": "chat.completion",
                    "choices": [{
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "{\"type\":\"wait\",\"duration_ms\":50}"
                        },
                        "finish_reason": "stop"
                    }]
                }))
            }
        }),
    );
    let llm_listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let llm_addr = llm_listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(llm_listener, mock_openai).await.unwrap();
    });

    let cfg_resp = client
        .post(format!("{base}/agent/config"))
        .json(&json!({
            "endpoint": format!("http://{llm_addr}/v1"),
            "model": "mock-orient-vlm",
            "running": false
        }))
        .send()
        .await
        .unwrap();
    assert_eq!(cfg_resp.status().as_u16(), 200);

    let step_resp = client
        .post(format!("{base}/agent/step"))
        .json(&json!({}))
        .send()
        .await
        .unwrap();
    assert_eq!(step_resp.status().as_u16(), 200);
    assert!(
        saw_rotated_webcam.load(std::sync::atomic::Ordering::Acquire),
        "LLM request did not receive rotated 32x64 webcam frame"
    );

    let _ = std::fs::remove_file(&persist_path);
}

#[tokio::test]
async fn cam_arm_rest_ws_telemetry_estop_423_relax_and_llm_action_work_end_to_end() {
    let (base, state) = spawn_test_server().await;
    let client = reqwest::Client::new();

    // 1. Starts relaxed at home (0, 45) with mock backend
    let st0: CamArmStatus = client
        .get(format!("{base}/cam-arm/status"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(st0.connected);
    assert!(!st0.enabled);
    assert_eq!(st0.backend, "mock");
    assert!((st0.pan_deg - 0.0).abs() < 1e-3);
    assert!((st0.pitch_deg - 45.0).abs() < 1e-3);
    assert_eq!(st0.pan_pulse_us, 0);
    assert_eq!(st0.pitch_pulse_us, 0);

    // 2. POST /cam-arm/move clamps out-of-range targets, enables PWM, and converges
    let mv_resp = client
        .post(format!("{base}/cam-arm/move"))
        .json(&json!({ "pan_deg": 150.0, "pitch_deg": 120.0, "speed_deg_s": 500.0 }))
        .send()
        .await
        .unwrap();
    assert_eq!(mv_resp.status().as_u16(), 200);
    let mv_body: CamArmResponse = mv_resp.json().await.unwrap();
    assert!(mv_body.ok);
    assert!(mv_body.cam_arm.enabled);
    assert!((mv_body.cam_arm.target_pan_deg - 90.0).abs() < 1e-3);
    assert!((mv_body.cam_arm.target_pitch_deg - 85.0).abs() < 1e-3);

    // Move to (15, 45) via POST /action and wait briefly for convergence
    let act_mv = client
        .post(format!("{base}/action"))
        .json(&json!({
            "type": "move_cam_arm",
            "pan_deg": 15.0,
            "pitch_deg": 45.0,
            "speed_deg_s": 120.0
        }))
        .send()
        .await
        .unwrap();
    assert_eq!(act_mv.status().as_u16(), 200);
    let act_body: ActionResponse = act_mv.json().await.unwrap();
    assert!(act_body.cam_arm.enabled);
    assert!((act_body.cam_arm.target_pan_deg - 15.0).abs() < 1e-3);

    // 3. Verify WS /ws/telemetry includes `cam_arm` telemetry object
    let ws_url = format!("{}/ws/telemetry", base.replacen("http://", "ws://", 1));
    let (mut ws, _resp) = tokio_tungstenite::connect_async(&ws_url)
        .await
        .expect("connect /ws/telemetry");
    let first_msg = tokio::time::timeout(Duration::from_secs(2), ws.next())
        .await
        .expect("timed out waiting for telemetry")
        .expect("stream ended")
        .expect("ws read error");
    let WsMessage::Text(first_text) = first_msg else {
        panic!("expected text telemetry JSON");
    };
    let snap: Value = serde_json::from_str(&first_text).expect("valid telemetry JSON");
    assert_eq!(snap["cam_arm"]["connected"], true);
    assert_eq!(snap["cam_arm"]["enabled"], true);
    assert_eq!(snap["cam_arm"]["backend"], "mock");
    assert!((snap["cam_arm"]["target_pan_deg"].as_f64().unwrap() - 15.0).abs() < 1e-3);
    let _ = ws.close(None).await;

    // 4. Trigger E-STOP -> immediately relaxes PWM & blocks move_cam_arm / /cam-arm/move / /cam-arm/home with 423,
    //    while STILL allowing /cam-arm/relax and Action::RelaxCamArm!
    let estop_resp: EstopResponse = client
        .post(format!("{base}/estop"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(estop_resp.estop_latched);

    let after_estop: CamArmStatus = client
        .get(format!("{base}/cam-arm/status"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(
        !after_estop.enabled,
        "E-STOP latch MUST immediately relax cam arm PWM"
    );
    assert_eq!(after_estop.pan_pulse_us, 0);
    assert_eq!(after_estop.pitch_pulse_us, 0);

    let locked_move = client
        .post(format!("{base}/cam-arm/move"))
        .json(&json!({ "pan_deg": 0.0, "pitch_deg": 45.0 }))
        .send()
        .await
        .unwrap();
    assert_eq!(locked_move.status().as_u16(), 423);

    let locked_home = client
        .post(format!("{base}/cam-arm/home"))
        .json(&json!({}))
        .send()
        .await
        .unwrap();
    assert_eq!(locked_home.status().as_u16(), 423);

    let locked_action = client
        .post(format!("{base}/action"))
        .json(&RobotAction::MoveCamArm {
            pan_deg: 10.0,
            pitch_deg: 50.0,
            speed_deg_s: Some(40.0),
        })
        .send()
        .await
        .unwrap();
    assert_eq!(locked_action.status().as_u16(), 423);

    // Relax MUST stay allowed even under latched E-STOP!
    let relax_rest = client
        .post(format!("{base}/cam-arm/relax"))
        .json(&json!({}))
        .send()
        .await
        .unwrap();
    assert_eq!(relax_rest.status().as_u16(), 200);

    let relax_action = client
        .post(format!("{base}/action"))
        .json(&RobotAction::RelaxCamArm)
        .send()
        .await
        .unwrap();
    assert_eq!(relax_action.status().as_u16(), 200);

    // 5. Clear E-STOP -> LLM AgentController observes `cam_arm` and emits `move_cam_arm`!
    let clear_resp = client
        .post(format!("{base}/estop/clear"))
        .json(&json!({ "confirm_token": DEFAULT_CLEAR_TOKEN }))
        .send()
        .await
        .unwrap();
    assert_eq!(clear_resp.status().as_u16(), 200);

    let saw_cam_arm_obs = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let saw_flag = Arc::clone(&saw_cam_arm_obs);
    let mock_openai = Router::new().route(
        "/v1/chat/completions",
        post(move |Json(body): Json<Value>| {
            let saw_flag = Arc::clone(&saw_flag);
            async move {
                let telemetry_text = body["messages"][1]["content"][0]["text"]
                    .as_str()
                    .unwrap_or("");
                if telemetry_text.contains("\"cam_arm\"") && telemetry_text.contains("\"pan_deg\"") {
                    saw_flag.store(true, std::sync::atomic::Ordering::Release);
                }
                Json(json!({
                    "id": "chatcmpl-cam-arm-test",
                    "object": "chat.completion",
                    "choices": [{
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "{\"type\":\"move_cam_arm\",\"pan_deg\":-25,\"pitch_deg\":70,\"speed_deg_s\":60}"
                        },
                        "finish_reason": "stop"
                    }]
                }))
            }
        }),
    );
    let llm_listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let llm_addr = llm_listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(llm_listener, mock_openai).await.unwrap();
    });

    let cfg_resp = client
        .post(format!("{base}/agent/config"))
        .json(&json!({
            "endpoint": format!("http://{llm_addr}/v1"),
            "model": "mock-cam-arm-vlm",
            "running": false
        }))
        .send()
        .await
        .unwrap();
    assert_eq!(cfg_resp.status().as_u16(), 200);

    let step_resp: AgentStepResponse = client
        .post(format!("{base}/agent/step"))
        .json(&json!({}))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(step_resp.ok);
    assert_eq!(step_resp.outcome.status_code, 200);
    assert!(saw_cam_arm_obs.load(std::sync::atomic::Ordering::Acquire));

    let st_llm = state.cam_arm.status();
    assert!(st_llm.enabled);
    assert!((st_llm.target_pan_deg - (-25.0)).abs() < 1e-3);
    assert!((st_llm.target_pitch_deg - 70.0).abs() < 1e-3);

    // Explicit POST /cam-arm/relax returns enabled=false
    let rel_body: CamArmResponse = client
        .post(format!("{base}/cam-arm/relax"))
        .json(&json!({}))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(rel_body.ok);
    assert!(!rel_body.cam_arm.enabled);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn recordings_start_stop_list_series_csv_and_ws_pcb_stream_end_to_end() {
    let (base, state) = spawn_test_server().await;
    let rec_dir = std::env::temp_dir().join(format!(
        "picker-it-rec-{}-{}",
        std::process::id(),
        monotonic_us()
    ));
    state.recorder.set_dir(rec_dir.clone());
    let client = reqwest::Client::new();

    // /ws/pcb: hello, then binary batches of 18 x i32 rows at full rate.
    let ws_url = format!("{}/ws/pcb", base.replacen("http://", "ws://", 1));
    let (mut ws, _) = tokio_tungstenite::connect_async(&ws_url)
        .await
        .expect("connect /ws/pcb");
    let hello = tokio::time::timeout(Duration::from_secs(2), ws.next())
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    let WsMessage::Text(hello) = hello else {
        panic!("expected hello text")
    };
    let hello: Value = serde_json::from_str(&hello).unwrap();
    assert_eq!(hello["type"], "hello");
    assert_eq!(hello["stride"], 18);
    assert_eq!(hello["columns"][0], "t_ms");
    let mut rows = 0usize;
    let deadline = tokio::time::Instant::now() + Duration::from_millis(600);
    while tokio::time::Instant::now() < deadline {
        if let Ok(Some(Ok(WsMessage::Binary(b)))) =
            tokio::time::timeout(Duration::from_millis(200), ws.next()).await
        {
            assert_eq!(b.len() % (18 * 4), 0);
            rows += b.len() / (18 * 4);
        }
    }
    assert!(rows > 150, "expected ~500 Hz mock samples, got {rows} rows");

    // Nothing recorded yet; stop without start is a 409.
    let list: Value = client
        .get(format!("{base}/recordings"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(list["active"].is_null());
    assert_eq!(list["recordings"].as_array().unwrap().len(), 0);
    assert_eq!(
        client
            .post(format!("{base}/recordings/stop"))
            .send()
            .await
            .unwrap()
            .status(),
        409
    );

    let started: Value = client
        .post(format!("{base}/recordings/start"))
        .json(&json!({"label": "Grip test"}))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    let id = started["id"].as_str().unwrap().to_string();
    assert!(id.ends_with("_grip-test"), "{id}");
    assert_eq!(started["tz"], "Europe/Zurich");
    assert_eq!(started["active"], true);
    assert_eq!(
        client
            .post(format!("{base}/recordings/start"))
            .json(&json!({}))
            .send()
            .await
            .unwrap()
            .status(),
        409
    );

    tokio::time::sleep(Duration::from_millis(400)).await;
    let snap: Value = client
        .get(format!("{base}/state"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(snap["recording"]["id"], id.as_str());
    assert!(snap["recording"]["samples"].as_u64().unwrap() > 100);

    let stopped: Value = client
        .post(format!("{base}/recordings/stop"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(stopped["active"], false);
    assert!(stopped["end_zurich"].is_string());
    let samples = stopped["samples"].as_u64().unwrap();
    assert!(samples > 150, "{samples}");
    assert_eq!(stopped["dropped_samples"], 0);

    let list: Value = client
        .get(format!("{base}/recordings"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(list["active"].is_null());
    assert_eq!(list["recordings"][0]["id"], id.as_str());

    let csv_resp = client
        .get(format!("{base}/recordings/{id}/csv"))
        .send()
        .await
        .unwrap();
    assert_eq!(csv_resp.status(), 200);
    assert!(csv_resp.headers()["content-disposition"]
        .to_str()
        .unwrap()
        .contains(&id));
    let csv = csv_resp.text().await.unwrap();
    assert!(csv.starts_with("t_s,time_zurich,seq,"));
    assert_eq!(csv.lines().count() as u64, samples + 1);

    let series: Value = client
        .get(format!("{base}/recordings/{id}/series?points=50"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(series["points"], 50);
    assert_eq!(series["t_s"].as_array().unwrap().len(), 50);
    assert_eq!(
        series["channels"]["az_mg"]["max"].as_array().unwrap().len(),
        50
    );

    assert_eq!(
        client
            .get(format!("{base}/recordings/nope/csv"))
            .send()
            .await
            .unwrap()
            .status(),
        400
    );
    assert_eq!(
        client
            .get(format!("{base}/recordings/2020-01-01_00-00-00/csv"))
            .send()
            .await
            .unwrap()
            .status(),
        404
    );
    let _ = std::fs::remove_dir_all(rec_dir);
}
