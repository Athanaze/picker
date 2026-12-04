use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use axum::body::Body;
use axum::http::{Request, StatusCode};
use base64::engine::general_purpose::STANDARD;
use base64::Engine;
use http_body_util::BodyExt;
use serde_json::{json, Value};
use tower::ServiceExt;

use agy_openai_proxy::agy::AgyManager;
use agy_openai_proxy::config::{Effort, ProxyConfig, ProxyMode};
use agy_openai_proxy::create_app;
use agy_openai_proxy::openai::{ChatCompletionResponse, ModelsListResponse};

/// Self-contained fast Python3 mock `agy` CLI implementing `models`, persistent `stream-json`,
/// oneshot `--print` (`json` and `stream-json`), `--json-schema`, `--sandbox`, `--settings`,
/// image file inspection, and programmable failure/timeout behaviors via prompt directives.
const MOCK_AGY_SCRIPT: &str = r#"#!/usr/bin/env python3
import json, os, re, sys, time

args = sys.argv[1:]

if args and args[0] == "models":
    sys.stderr.write("Fetching available models...\n")
    print("gemini-4-hydrogen-low\tGemini 4 Hydrogen (Low)")
    print("gemini-4-carbon-low\tGemini 4 Carbon (Low)")
    print("gemini-4-neon-low\tGemini 4 Neon (Low)")
    sys.exit(0)

# Optional simulation: unsupported stream-json flag.
if os.environ.get("MOCK_AGY_NO_STREAM_JSON") == "1" and "--input-format" in args:
    sys.stderr.write("flag provided but not defined: -input-format\n")
    sys.exit(2)

def get_flag(name, default=None):
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default

def get_all_flags(name):
    out = []
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            out.append(args[i + 1])
        elif a.startswith(name + "="):
            out.append(a.split("=", 1)[1])
    return out

model = get_flag("--model", "gemini-4-hydrogen-low")
effort = get_flag("--effort", "low")
input_format = get_flag("--input-format", "text")
output_format = get_flag("--output-format", "text")
json_schema = get_flag("--json-schema", None)
settings_raw = get_flag("--settings", None)
sandbox = "--sandbox" in args
disable_slash = "--disable-slash-commands" in args
add_dirs = get_all_flags("--add-dir")

if model == "does-not-exist-model":
    err = f'invalid model selection (--model "{model}" --effort "{effort}"): model {model} is not recognized as a known model'
    payload = {
        "conversation_id": "",
        "status": "ERROR",
        "response": "",
        "error": err,
        "duration_seconds": 0.0,
        "num_turns": 0,
        "usage": {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "cache_read_tokens": 0, "total_tokens": 0},
    }
    if output_format == "stream-json":
        print(json.dumps({"event": "result", "result": payload}), flush=True)
    else:
        print(json.dumps(payload), flush=True)
    sys.exit(1)

def inspect_images(prompt_text):
    paths = re.findall(r"\[Attached Image #\d+: ([^\]]+)\]", prompt_text)
    info = []
    for p in paths:
        with open(p, "rb") as f:
            data = f.read()
        info.append({
            "path": p,
            "bytes": len(data),
            "magic_hex": data[:4].hex(),
        })
    return info

def handle_prompt(prompt_text, turn_idx):
    if "SLEEP_FOREVER" in prompt_text:
        time.sleep(5.0)

    if "FORCE_TURN_ERROR" in prompt_text:
        return None, "simulated upstream failure", None

    if "CRASH_AFTER_TURN_1" in prompt_text and turn_idx == 1:
        # Respond cleanly on turn 1, caller will crash on turn 2.
        pass

    imgs = inspect_images(prompt_text)

    if json_schema is not None:
        parsed_schema = json.loads(json_schema)
        structured = {
            "action": "stop",
            "reason": "schema_ok",
            "schema_props": sorted(parsed_schema.get("properties", {}).keys()),
            "pid": os.getpid(),
            "turn": turn_idx,
            "images": len(imgs),
        }
        # Deliberately include prose preamble in `response` to verify proxy prefers `structured_output`.
        raw_resp = "Here is your JSON:\n" + json.dumps(structured) + "\n"
        return raw_resp, None, structured

    if "RETURN_FENCED_JSON" in prompt_text:
        return '```json\n{"ok": true, "mode": "json_object", "pid": ' + str(os.getpid()) + '}\n```', None, None

    if "RETURN_TOOL_CALL" in prompt_text:
        return '```json\n{"tool_calls":[{"name":"move_arm","arguments":{"x":0.25,"y":0.1}}]}\n```', None, None

    if imgs:
        settings_ok = False
        if settings_raw:
            s = json.loads(settings_raw)
            deny = s.get("permissions", {}).get("deny", [])
            settings_ok = "command(*)" in deny and "write_file(*)" in deny
        body = json.dumps({
            "pid": os.getpid(),
            "turn": turn_idx,
            "sandbox": sandbox,
            "disable_slash": disable_slash,
            "settings_ok": settings_ok,
            "add_dir_count": len(add_dirs),
            "images": imgs,
        })
        return body, None, None

    return f"ECHO pid={os.getpid()} turn={turn_idx} model={model} effort={effort} text={prompt_text.strip()}", None, None

if input_format == "stream-json":
    conv_id = f"conv-{os.getpid()}"
    print(json.dumps({
        "event": "init",
        "conversation_id": conv_id,
        "init": {"model": model, "cwd": os.getcwd(), "tools": ["read_file"], "permission_mode": "request-review"}
    }), flush=True)

    turn_idx = 0
    cum_in = 0
    cum_out = 0
    crash_next = False
    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        if crash_next:
            sys.stderr.write("simulated worker death before output\n")
            sys.stderr.flush()
            sys.exit(1)
        msg = json.loads(raw_line)
        content = msg.get("message", {}).get("content", "")
        if "DIE_NEXT_TURN" in content:
            crash_next = True
        turn_idx += 1
        resp_text, err_msg, structured = handle_prompt(content, turn_idx)
        if err_msg is not None:
            print(json.dumps({
                "event": "result",
                "result": {
                    "conversation_id": conv_id,
                    "status": "ERROR",
                    "response": "",
                    "error": err_msg,
                    "duration_seconds": 0.01,
                    "num_turns": turn_idx,
                    "usage": {"input_tokens": cum_in, "output_tokens": cum_out, "total_tokens": cum_in + cum_out}
                }
            }), flush=True)
            continue

        # Stream response in 3 incremental deltas.
        chunk_size = max(1, len(resp_text) // 3)
        for off in range(0, len(resp_text), chunk_size):
            piece = resp_text[off:off + chunk_size]
            print(json.dumps({
                "event": "step_update",
                "step_update": {
                    "conversation_id": conv_id,
                    "step_index": turn_idx * 2,
                    "state": "ACTIVE",
                    "step_type": "agent_response",
                    "text_delta": piece,
                }
            }), flush=True)

        cum_in += 100
        cum_out += 25
        res_obj = {
            "conversation_id": conv_id,
            "status": "SUCCESS",
            "response": resp_text,
            "duration_seconds": 0.02,
            "num_turns": turn_idx,
            "usage": {
                "input_tokens": cum_in,
                "output_tokens": cum_out,
                "thinking_tokens": 0,
                "cache_read_tokens": 0,
                "total_tokens": cum_in + cum_out,
            },
        }
        if structured is not None:
            res_obj["structured_output"] = structured
        print(json.dumps({"event": "result", "result": res_obj}), flush=True)
    sys.exit(0)

# Oneshot `--print=<prompt>` path.
prompt = get_flag("--print", "")
resp_text, err_msg, structured = handle_prompt(prompt, 1)
if err_msg is not None:
    payload = {
        "conversation_id": "oneshot-err",
        "status": "ERROR",
        "response": "",
        "error": err_msg,
        "duration_seconds": 0.01,
        "num_turns": 1,
        "usage": {"input_tokens": 10, "output_tokens": 0, "total_tokens": 10},
    }
    if output_format == "stream-json":
        print(json.dumps({"event": "result", "result": payload}), flush=True)
    else:
        print(json.dumps(payload), flush=True)
    sys.exit(1)

res_obj = {
    "conversation_id": f"oneshot-{os.getpid()}",
    "status": "SUCCESS",
    "response": resp_text,
    "duration_seconds": 0.02,
    "num_turns": 1,
    "usage": {
        "input_tokens": 50,
        "output_tokens": 12,
        "thinking_tokens": 0,
        "cache_read_tokens": 0,
        "total_tokens": 62,
    },
}
if structured is not None:
    res_obj["structured_output"] = structured

if output_format == "stream-json":
    print(json.dumps({"event": "init", "conversation_id": res_obj["conversation_id"], "init": {"model": model}}), flush=True)
    mid = max(1, len(resp_text) // 2)
    for piece in [resp_text[:mid], resp_text[mid:]]:
        if piece:
            print(json.dumps({
                "event": "step_update",
                "step_update": {
                    "conversation_id": res_obj["conversation_id"],
                    "step_index": 1,
                    "state": "ACTIVE",
                    "step_type": "agent_response",
                    "text_delta": piece,
                }
            }), flush=True)
    print(json.dumps({"event": "result", "result": res_obj}), flush=True)
else:
    print(json.dumps(res_obj), flush=True)
"#;

struct TestHarness {
    root: PathBuf,
    image_dir: PathBuf,
    agy: Arc<AgyManager>,
    router: axum::Router,
}

impl TestHarness {
    fn new(mode: ProxyMode, timeout_secs: u64, no_stream_json: bool) -> Self {
        let root = std::env::temp_dir().join(format!(
            "agy_proxy_it_{}",
            uuid::Uuid::new_v4().simple()
        ));
        let image_dir = root.join("shm_images");
        std::fs::create_dir_all(&image_dir).unwrap();

        let mock_bin = if no_stream_json {
            let inner = root.join("mock_agy_inner.py");
            std::fs::write(&inner, MOCK_AGY_SCRIPT).unwrap();
            std::fs::set_permissions(&inner, std::fs::Permissions::from_mode(0o755)).unwrap();

            let wrapper = root.join("mock_agy_no_stream.sh");
            std::fs::write(
                &wrapper,
                format!(
                    "#!/bin/sh\nMOCK_AGY_NO_STREAM_JSON=1 exec \"{}\" \"$@\"\n",
                    inner.display()
                ),
            )
            .unwrap();
            std::fs::set_permissions(&wrapper, std::fs::Permissions::from_mode(0o755)).unwrap();
            wrapper
        } else {
            let p = root.join("mock_agy.py");
            std::fs::write(&p, MOCK_AGY_SCRIPT).unwrap();
            std::fs::set_permissions(&p, std::fs::Permissions::from_mode(0o755)).unwrap();
            p
        };

        let cfg = ProxyConfig {
            listen: "127.0.0.1:0".parse().unwrap(),
            agy_bin: mock_bin.to_string_lossy().to_string(),
            default_model: "gemini-4-hydrogen-low".to_string(),
            force_default_model: false,
            effort: Effort::Low,
            mode,
            timeout_secs,
            sandbox: true,
            image_dir: image_dir.clone(),
            max_warm_sessions: 4,
            max_turns_per_session: 24,
            prewarm: false,
            model_cache_secs: 300,
            max_image_bytes: 5 * 1024 * 1024,
        };

        let (agy, router) = create_app(cfg).expect("create_app");
        Self {
            root,
            image_dir,
            agy,
            router,
        }
    }

    async fn get(&self, uri: &str) -> (StatusCode, axum::http::HeaderMap, Vec<u8>) {
        let req = Request::builder()
            .method("GET")
            .uri(uri)
            .body(Body::empty())
            .unwrap();
        let resp = self.router.clone().oneshot(req).await.unwrap();
        let status = resp.status();
        let headers = resp.headers().clone();
        let bytes = resp.into_body().collect().await.unwrap().to_bytes().to_vec();
        (status, headers, bytes)
    }

    async fn post_json(
        &self,
        uri: &str,
        body: &Value,
    ) -> (StatusCode, axum::http::HeaderMap, Vec<u8>) {
        let req = Request::builder()
            .method("POST")
            .uri(uri)
            .header("content-type", "application/json")
            .body(Body::from(serde_json::to_vec(body).unwrap()))
            .unwrap();
        let resp = self.router.clone().oneshot(req).await.unwrap();
        let status = resp.status();
        let headers = resp.headers().clone();
        let bytes = resp.into_body().collect().await.unwrap().to_bytes().to_vec();
        (status, headers, bytes)
    }

    fn count_image_entries(&self) -> usize {
        count_dir_entries(&self.image_dir)
    }
}

impl Drop for TestHarness {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.root);
    }
}

fn count_dir_entries(dir: &Path) -> usize {
    std::fs::read_dir(dir)
        .map(|it| it.filter_map(Result::ok).count())
        .unwrap_or(0)
}

#[tokio::test]
async fn health_and_models_endpoints() {
    let h = TestHarness::new(ProxyMode::Persistent, 15, false);

    let (status, _, bytes) = h.get("/health").await;
    assert_eq!(status, StatusCode::OK);
    let health: Value = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(health["status"], "ok");
    assert_eq!(health["warm_sessions"], 0);
    assert_eq!(health["mode"], "persistent");

    let (status, _, bytes) = h.get("/v1/models").await;
    assert_eq!(status, StatusCode::OK);
    let list: ModelsListResponse = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(list.object, "list");
    assert_eq!(list.data.len(), 3);
    assert_eq!(list.data[0].id, "gemini-4-hydrogen-low");

    let (status, _, bytes) = h.get("/v1/models/gemini-4-carbon-low").await;
    assert_eq!(status, StatusCode::OK);
    let single: Value = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(single["id"], "gemini-4-carbon-low");

    let (status, _, _) = h.get("/v1/models/nonexistent").await;
    assert_eq!(status, StatusCode::NOT_FOUND);

    h.agy.shutdown().await;
}

#[tokio::test]
async fn persistent_reuses_warm_worker_and_computes_delta_usage() {
    let h = TestHarness::new(ProxyMode::Persistent, 15, false);

    let body1 = json!({
        "model": "gemini-4-hydrogen-low",
        "messages": [{"role": "user", "content": "first ping"}]
    });
    let (status1, headers1, bytes1) = h.post_json("/v1/chat/completions", &body1).await;
    assert_eq!(status1, StatusCode::OK);
    assert_eq!(headers1["x-agy-mode"], "persistent");
    assert_eq!(headers1["x-agy-session-reused"], "false");
    assert!(headers1["x-proxy-overhead-us"].to_str().unwrap().parse::<u64>().is_ok());
    let resp1: ChatCompletionResponse = serde_json::from_slice(&bytes1).unwrap();
    assert_eq!(resp1.usage.prompt_tokens, 100);
    assert_eq!(resp1.usage.completion_tokens, 25);
    let text1 = resp1.choices[0].message.content.as_deref().unwrap();
    let pid1 = text1
        .split_whitespace()
        .find(|w| w.starts_with("pid="))
        .unwrap()
        .to_string();
    assert!(text1.contains("turn=1"));

    // Health should now report 1 warm session!
    let (_, _, hbytes) = h.get("/health").await;
    let health: Value = serde_json::from_slice(&hbytes).unwrap();
    assert_eq!(health["warm_sessions"], 1);

    // Second request reuses exact same PID and gets delta usage (100/25, NOT 200/50!).
    let body2 = json!({
        "model": "gemini-4-hydrogen-low",
        "messages": [{"role": "user", "content": "second ping"}]
    });
    let (status2, headers2, bytes2) = h.post_json("/v1/chat/completions", &body2).await;
    assert_eq!(status2, StatusCode::OK);
    assert_eq!(headers2["x-agy-session-reused"], "true");
    assert_eq!(headers2["x-agy-spawn-ms"], "0");
    let resp2: ChatCompletionResponse = serde_json::from_slice(&bytes2).unwrap();
    assert_eq!(resp2.usage.prompt_tokens, 100);
    assert_eq!(resp2.usage.completion_tokens, 25);
    assert_eq!(resp2.usage.total_tokens, 125);
    let text2 = resp2.choices[0].message.content.as_deref().unwrap();
    assert!(text2.contains(&pid1), "expected warm worker reuse ({pid1}), got {text2}");
    assert!(text2.contains("turn=2"));

    h.agy.shutdown().await;
}

#[tokio::test]
async fn multimodal_base64_jpeg_extraction_sandbox_and_cleanup() {
    let h = TestHarness::new(ProxyMode::Persistent, 15, false);

    let fake_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF_TEST_FRAME_0\xff\xd9";
    let fake_png = b"\x89PNG\r\n\x1a\nTEST_FRAME_1";
    let jpg_uri = format!("data:image/jpeg;base64,{}", STANDARD.encode(fake_jpg));
    let png_uri = format!("data:image/png;base64,{}", STANDARD.encode(fake_png));

    let body = json!({
        "model": "gemini-4-hydrogen-low",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "Inspect both camera frames"},
                {"type": "image_url", "image_url": {"url": jpg_uri, "detail": "low"}},
                {"type": "image_url", "image_url": {"url": png_uri}}
            ]
        }]
    });

    let (status, headers, bytes) = h.post_json("/v1/chat/completions", &body).await;
    assert_eq!(status, StatusCode::OK);
    assert!(headers["x-agy-decode-us"].to_str().unwrap().parse::<u64>().is_ok());

    let resp: ChatCompletionResponse = serde_json::from_slice(&bytes).unwrap();
    let payload: Value =
        serde_json::from_str(resp.choices[0].message.content.as_deref().unwrap()).unwrap();
    assert_eq!(payload["sandbox"], true);
    assert_eq!(payload["disable_slash"], true);
    assert_eq!(payload["settings_ok"], true);
    assert!(payload["add_dir_count"].as_u64().unwrap() >= 1);

    let imgs = payload["images"].as_array().unwrap();
    assert_eq!(imgs.len(), 2);
    assert_eq!(imgs[0]["bytes"], fake_jpg.len());
    assert_eq!(imgs[0]["magic_hex"], "ffd8ffe0");
    assert_eq!(imgs[1]["bytes"], fake_png.len());
    assert_eq!(imgs[1]["magic_hex"], "89504e47");

    // Verify per-request RAM dir was cleaned up completely!
    assert_eq!(
        h.count_image_entries(),
        0,
        "decoded image directory leaked under image_root"
    );

    h.agy.shutdown().await;
}

#[tokio::test]
async fn json_schema_and_json_object_and_tools() {
    let h = TestHarness::new(ProxyMode::Persistent, 15, false);

    // 1. json_schema -> maps directly to `--json-schema` and returns clean `structured_output`.
    let schema_req = json!({
        "model": "gemini-4-hydrogen-low",
        "messages": [{"role": "user", "content": "Decide robot move"}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "robot_cmd",
                "schema": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string"},
                        "reason": {"type": "string"}
                    },
                    "required": ["action", "reason"]
                }
            }
        }
    });
    let (status, _, bytes) = h.post_json("/v1/chat/completions", &schema_req).await;
    assert_eq!(status, StatusCode::OK);
    let resp: ChatCompletionResponse = serde_json::from_slice(&bytes).unwrap();
    let parsed: Value =
        serde_json::from_str(resp.choices[0].message.content.as_deref().unwrap()).unwrap();
    assert_eq!(parsed["action"], "stop");
    assert_eq!(parsed["reason"], "schema_ok");
    assert_eq!(parsed["schema_props"], json!(["action", "reason"]));

    // 2. json_object -> strips markdown code fences cleanly.
    let obj_req = json!({
        "messages": [{"role": "user", "content": "RETURN_FENCED_JSON"}],
        "response_format": {"type": "json_object"}
    });
    let (status, _, bytes) = h.post_json("/v1/chat/completions", &obj_req).await;
    assert_eq!(status, StatusCode::OK);
    let resp: ChatCompletionResponse = serde_json::from_slice(&bytes).unwrap();
    let parsed: Value =
        serde_json::from_str(resp.choices[0].message.content.as_deref().unwrap()).unwrap();
    assert_eq!(parsed["ok"], true);
    assert_eq!(parsed["mode"], "json_object");

    // 3. tools + tool_choice -> returns structured OpenAI tool_calls.
    let tool_req = json!({
        "messages": [{"role": "user", "content": "RETURN_TOOL_CALL"}],
        "tools": [{
            "type": "function",
            "function": {
                "name": "move_arm",
                "parameters": {"type": "object", "properties": {"x": {"type": "number"}}}
            }
        }],
        "tool_choice": {"type": "function", "function": {"name": "move_arm"}}
    });
    let (status, _, bytes) = h.post_json("/v1/chat/completions", &tool_req).await;
    assert_eq!(status, StatusCode::OK);
    let resp: ChatCompletionResponse = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(resp.choices[0].finish_reason, "tool_calls");
    assert!(resp.choices[0].message.content.is_none());
    let calls = resp.choices[0].message.tool_calls.as_ref().unwrap();
    assert_eq!(calls.len(), 1);
    assert_eq!(calls[0].function.name, "move_arm");
    let args: Value = serde_json::from_str(&calls[0].function.arguments).unwrap();
    assert_eq!(args["x"], 0.25);

    h.agy.shutdown().await;
}

#[tokio::test]
async fn sse_streaming_emits_deltas_usage_done_and_cleans_images() {
    let h = TestHarness::new(ProxyMode::Persistent, 15, false);

    let fake_jpg = b"\xff\xd8\xff\xe0STREAM_JPG\xff\xd9";
    let jpg_uri = format!("data:image/jpeg;base64,{}", STANDARD.encode(fake_jpg));

    let body = json!({
        "model": "gemini-4-hydrogen-low",
        "stream": true,
        "stream_options": {"include_usage": true},
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "stream frame"},
                {"type": "image_url", "image_url": {"url": jpg_uri}}
            ]
        }]
    });

    let (status, headers, bytes) = h.post_json("/v1/chat/completions", &body).await;
    assert_eq!(status, StatusCode::OK);
    assert!(headers["content-type"]
        .to_str()
        .unwrap()
        .contains("text/event-stream"));
    assert!(headers["x-proxy-overhead-us"].to_str().unwrap().parse::<u64>().is_ok());

    let sse_text = String::from_utf8(bytes).unwrap();
    let mut assembled = String::new();
    let mut saw_role = false;
    let mut saw_stop = false;
    let mut saw_usage = false;
    let mut saw_done = false;
    let mut delta_chunks = 0usize;

    for line in sse_text.lines() {
        let Some(data) = line.strip_prefix("data: ") else {
            continue;
        };
        if data == "[DONE]" {
            saw_done = true;
            continue;
        }
        let chunk: Value = serde_json::from_str(data).unwrap();
        assert_eq!(chunk["object"], "chat.completion.chunk");
        if chunk.get("usage").and_then(|u| u.as_object()).is_some() {
            saw_usage = true;
            assert_eq!(chunk["usage"]["total_tokens"], 125);
        }
        if let Some(choice) = chunk["choices"].as_array().and_then(|a| a.first()) {
            if choice["delta"]["role"] == "assistant" {
                saw_role = true;
            }
            if let Some(c) = choice["delta"]["content"].as_str() {
                if !c.is_empty() {
                    assembled.push_str(c);
                    delta_chunks += 1;
                }
            }
            if choice["finish_reason"] == "stop" {
                saw_stop = true;
            }
        }
    }

    assert!(saw_role, "missing initial assistant role chunk");
    assert!(delta_chunks >= 2, "expected multiple streamed delta chunks, got {delta_chunks}");
    assert!(saw_stop, "missing finish_reason=stop chunk");
    assert!(saw_usage, "missing stream_options.include_usage chunk");
    assert!(saw_done, "missing [DONE] marker");

    let parsed: Value = serde_json::from_str(&assembled).unwrap();
    assert_eq!(parsed["images"][0]["bytes"], fake_jpg.len());

    // Wait briefly for spawned SSE task cleanup if still unwinding, then verify 0 leaked dirs.
    tokio::time::sleep(std::time::Duration::from_millis(50)).await;
    assert_eq!(h.count_image_entries(), 0);

    h.agy.shutdown().await;
}

#[tokio::test]
async fn oneshot_mode_json_and_streaming() {
    let h = TestHarness::new(ProxyMode::Oneshot, 15, false);

    let (status, headers, bytes) = h
        .post_json(
            "/v1/chat/completions",
            &json!({
                "model": "gemini-4-hydrogen-low",
                "messages": [{"role": "user", "content": "oneshot hello"}]
            }),
        )
        .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(headers["x-agy-mode"], "oneshot");
    assert_eq!(headers["x-agy-session-reused"], "false");
    let resp: ChatCompletionResponse = serde_json::from_slice(&bytes).unwrap();
    assert!(resp.choices[0]
        .message
        .content
        .as_deref()
        .unwrap()
        .contains("oneshot hello"));
    assert_eq!(resp.usage.total_tokens, 62);

    // Streaming in oneshot mode also streams SSE cleanly.
    let (status, headers, bytes) = h
        .post_json(
            "/v1/chat/completions",
            &json!({
                "model": "gemini-4-hydrogen-low",
                "stream": true,
                "messages": [{"role": "user", "content": "oneshot stream"}]
            }),
        )
        .await;
    assert_eq!(status, StatusCode::OK);
    assert!(headers["content-type"]
        .to_str()
        .unwrap()
        .contains("text/event-stream"));
    let sse = String::from_utf8(bytes).unwrap();
    assert!(sse.contains("oneshot"));
    assert!(sse.contains("data: [DONE]"));

    h.agy.shutdown().await;
}

#[tokio::test]
async fn persistent_auto_respawns_stale_worker_and_falls_back_to_oneshot() {
    // Part A: stale worker dies on turn 2 -> auto-respawns seamlessly!
    let h = TestHarness::new(ProxyMode::Persistent, 15, false);

    let (s1, _, b1) = h
        .post_json(
            "/v1/chat/completions",
            &json!({"messages": [{"role": "user", "content": "DIE_NEXT_TURN"}]}),
        )
        .await;
    assert_eq!(s1, StatusCode::OK);
    let r1: ChatCompletionResponse = serde_json::from_slice(&b1).unwrap();
    let pid1 = r1.choices[0]
        .message
        .content
        .as_deref()
        .unwrap()
        .split_whitespace()
        .find(|w| w.starts_with("pid="))
        .unwrap()
        .to_string();

    // Next request checks out the doomed worker, sees it die before emitting output,
    // auto-respawns a fresh worker, and succeeds with a new PID!
    let (s2, h2, b2) = h
        .post_json(
            "/v1/chat/completions",
            &json!({"messages": [{"role": "user", "content": "after crash"}]}),
        )
        .await;
    assert_eq!(s2, StatusCode::OK);
    assert_eq!(h2["x-agy-session-reused"], "false");
    let r2: ChatCompletionResponse = serde_json::from_slice(&b2).unwrap();
    let text2 = r2.choices[0].message.content.as_deref().unwrap();
    assert!(!text2.contains(&pid1), "expected respawned PID different from {pid1}, got {text2}");
    assert!(text2.contains("after crash"));
    h.agy.shutdown().await;

    // Part B: binary rejects `--input-format stream-json` -> transparent oneshot fallback!
    let h_fb = TestHarness::new(ProxyMode::Persistent, 15, true);
    let (sf, hf, bf) = h_fb
        .post_json(
            "/v1/chat/completions",
            &json!({"messages": [{"role": "user", "content": "fallback check"}]}),
        )
        .await;
    assert_eq!(sf, StatusCode::OK);
    assert_eq!(hf["x-agy-mode"], "oneshot");
    let rf: ChatCompletionResponse = serde_json::from_slice(&bf).unwrap();
    assert!(rf.choices[0]
        .message
        .content
        .as_deref()
        .unwrap()
        .contains("fallback check"));
    h_fb.agy.shutdown().await;
}

#[tokio::test]
async fn timeout_and_error_propagation_and_cleanup() {
    let h = TestHarness::new(ProxyMode::Persistent, 1, false);

    // 1. Timeout -> 504 Gateway Timeout + image dir cleaned up + no poisoned warm worker.
    let fake_jpg = b"\xff\xd8\xff\xe0TIMEOUT\xff\xd9";
    let jpg_uri = format!("data:image/jpeg;base64,{}", STANDARD.encode(fake_jpg));
    let (st, _, bt) = h
        .post_json(
            "/v1/chat/completions",
            &json!({
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "SLEEP_FOREVER"},
                        {"type": "image_url", "image_url": {"url": jpg_uri}}
                    ]
                }]
            }),
        )
        .await;
    assert_eq!(st, StatusCode::GATEWAY_TIMEOUT);
    let err_json: Value = serde_json::from_slice(&bt).unwrap();
    assert_eq!(err_json["error"]["code"], "upstream_timeout");
    assert_eq!(h.count_image_entries(), 0);
    assert_eq!(h.agy.warm_session_count().await, 0);

    // 2. Invalid model -> 400 Bad Request (`model_not_found`).
    let (sm, _, bm) = h
        .post_json(
            "/v1/chat/completions",
            &json!({
                "model": "does-not-exist-model",
                "messages": [{"role": "user", "content": "hi"}]
            }),
        )
        .await;
    assert_eq!(sm, StatusCode::BAD_REQUEST);
    let err_m: Value = serde_json::from_slice(&bm).unwrap();
    assert_eq!(err_m["error"]["code"], "model_not_found");

    // 3. Upstream turn error -> 502 Bad Gateway.
    let (se, _, be) = h
        .post_json(
            "/v1/chat/completions",
            &json!({"messages": [{"role": "user", "content": "FORCE_TURN_ERROR"}]}),
        )
        .await;
    assert_eq!(se, StatusCode::BAD_GATEWAY);
    let err_e: Value = serde_json::from_slice(&be).unwrap();
    assert_eq!(err_e["error"]["code"], "agy_turn_failed");
    assert!(err_e["error"]["message"]
        .as_str()
        .unwrap()
        .contains("simulated upstream failure"));

    // 4. Empty messages -> 400 Bad Request.
    let (s0, _, b0) = h
        .post_json("/v1/chat/completions", &json!({"messages": []}))
        .await;
    assert_eq!(s0, StatusCode::BAD_REQUEST);
    let err_0: Value = serde_json::from_slice(&b0).unwrap();
    assert_eq!(err_0["error"]["code"], "empty_messages");

    // 5. Invalid image URL -> 400 Bad Request.
    let (si, _, bi) = h
        .post_json(
            "/v1/chat/completions",
            &json!({
                "messages": [{
                    "role": "user",
                    "content": [{"type": "image_url", "image_url": {"url": "https://not-allowed/x.jpg"}}]
                }]
            }),
        )
        .await;
    assert_eq!(si, StatusCode::BAD_REQUEST);
    let err_i: Value = serde_json::from_slice(&bi).unwrap();
    assert_eq!(err_i["error"]["code"], "invalid_image");

    h.agy.shutdown().await;
}

#[tokio::test]
async fn sse_streaming_with_json_schema_emits_clean_structured_json() {
    let h = TestHarness::new(ProxyMode::Persistent, 15, false);

    let req = json!({
        "model": "gemini-4-hydrogen-low",
        "stream": true,
        "messages": [{"role": "user", "content": "Decide action"}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "robot_action",
                "schema": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string"},
                        "reason": {"type": "string"}
                    },
                    "required": ["action", "reason"]
                }
            }
        }
    });

    let (status, _, bytes) = h.post_json("/v1/chat/completions", &req).await;
    assert_eq!(status, StatusCode::OK);

    let sse_text = String::from_utf8(bytes).unwrap();
    let mut assembled = String::new();
    for line in sse_text.lines() {
        let Some(data) = line.strip_prefix("data: ") else {
            continue;
        };
        if data == "[DONE]" {
            continue;
        }
        let chunk: Value = serde_json::from_str(data).unwrap();
        if let Some(c) = chunk["choices"]
            .as_array()
            .and_then(|a| a.first())
            .and_then(|c| c["delta"]["content"].as_str())
        {
            assembled.push_str(c);
        }
    }

    // Must be pure JSON from `structured_output`, without the mock's "Here is your JSON:" prose!
    let parsed: Value = serde_json::from_str(&assembled)
        .unwrap_or_else(|e| panic!("expected clean JSON from SSE stream, got {assembled:?}: {e}"));
    assert_eq!(parsed["action"], "stop");
    assert_eq!(parsed["reason"], "schema_ok");

    h.agy.shutdown().await;
}

#[tokio::test]
async fn session_rotates_after_max_turns_and_prewarms_replacement() {
    let root = std::env::temp_dir().join(format!(
        "agy_proxy_rot_{}",
        uuid::Uuid::new_v4().simple()
    ));
    let image_dir = root.join("shm_images");
    std::fs::create_dir_all(&image_dir).unwrap();
    let mock_bin = root.join("mock_agy.py");
    std::fs::write(&mock_bin, MOCK_AGY_SCRIPT).unwrap();
    std::fs::set_permissions(&mock_bin, std::fs::Permissions::from_mode(0o755)).unwrap();

    let cfg = ProxyConfig {
        listen: "127.0.0.1:0".parse().unwrap(),
        agy_bin: mock_bin.to_string_lossy().to_string(),
        default_model: "gemini-4-hydrogen-low".to_string(),
        force_default_model: false,
        effort: Effort::Low,
        mode: ProxyMode::Persistent,
        timeout_secs: 15,
        sandbox: true,
        image_dir: image_dir.clone(),
        max_warm_sessions: 2,
        max_turns_per_session: 2,
        prewarm: false,
        model_cache_secs: 300,
        max_image_bytes: 1024 * 1024,
    };

    let (agy, router) = create_app(cfg).unwrap();
    let send = |prompt: &str| {
        let router = router.clone();
        let body = json!({"messages": [{"role": "user", "content": prompt}]});
        async move {
            let req = Request::builder()
                .method("POST")
                .uri("/v1/chat/completions")
                .header("content-type", "application/json")
                .body(Body::from(serde_json::to_vec(&body).unwrap()))
                .unwrap();
            let resp = router.oneshot(req).await.unwrap();
            let status = resp.status();
            let headers = resp.headers().clone();
            let bytes = resp.into_body().collect().await.unwrap().to_bytes().to_vec();
            (status, headers, bytes)
        }
    };

    let (s1, h1, b1) = send("t1").await;
    assert_eq!(s1, StatusCode::OK);
    assert_eq!(h1["x-agy-session-reused"], "false");
    let r1: ChatCompletionResponse = serde_json::from_slice(&b1).unwrap();
    let pid1 = r1.choices[0]
        .message
        .content
        .as_deref()
        .unwrap()
        .split_whitespace()
        .find(|w| w.starts_with("pid="))
        .unwrap()
        .to_string();

    let (s2, h2, b2) = send("t2").await;
    assert_eq!(s2, StatusCode::OK);
    assert_eq!(h2["x-agy-session-reused"], "true");
    let r2: ChatCompletionResponse = serde_json::from_slice(&b2).unwrap();
    assert!(r2.choices[0].message.content.as_deref().unwrap().contains(&pid1));

    // Wait briefly for background pre-warm replacement spawned after turn 2 retirement.
    for _ in 0..40 {
        if agy.warm_session_count().await >= 1 {
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(25)).await;
    }
    assert_eq!(agy.warm_session_count().await, 1);

    let (s3, h3, b3) = send("t3").await;
    assert_eq!(s3, StatusCode::OK);
    assert_eq!(h3["x-agy-session-reused"], "true");
    let r3: ChatCompletionResponse = serde_json::from_slice(&b3).unwrap();
    let text3 = r3.choices[0].message.content.as_deref().unwrap();
    assert!(!text3.contains(&pid1), "expected rotated PID != {pid1}, got {text3}");
    assert!(text3.contains("turn=1"));

    agy.shutdown().await;
    let _ = std::fs::remove_dir_all(&root);
}
