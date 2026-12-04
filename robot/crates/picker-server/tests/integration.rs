//! End-to-end integration tests for `picker-server` HTTP API, `< 1 ms` crash E-STOP -> HTTP 423,
//! human E-STOP clear, live MJPEG streaming, and OpenAI closed-loop agent runner (local + remote-Pi).

use std::sync::Arc;

use axum::routing::post;
use axum::{Json, Router};
use futures_util::StreamExt;
use picker_cam::MjpegStreamParser;
use picker_core::RobotAction;
use picker_pcb::CrashKind;
use picker_safety::DEFAULT_CLEAR_TOKEN;
use picker_server::api::{EstopResponse, HealthResponse, StateResponse};
use picker_server::{build_router, run_agent_loop, AgentLoopConfig, AppState};
use serde_json::{json, Value};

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
