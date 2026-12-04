use std::path::PathBuf;

use base64::engine::general_purpose::STANDARD;
use base64::Engine;
use serde_json::{json, Value};

use agy_openai_proxy::agy::{build_readonly_settings, parse_agy_models_output};
use agy_openai_proxy::images::{ExtractedImages, ImageDecodeError};
use agy_openai_proxy::openai::ChatCompletionRequest;
use agy_openai_proxy::prompt::{
    apply_stop_sequences, finalize_output, parse_json_loose, prepare_prompt_and_images,
};

#[test]
fn parses_agy_models_with_tabs_spinner_and_ansi() {
    let raw = "\r\x1b[2K⠋ Fetching available models...\r\x1b[2Kgemini-4-hydrogen-low\tGemini 4 Hydrogen (Low)\n\
               gemini-4-carbon-low\tGemini 4 Carbon (Low)\n\
               \n\
               claude-sonnet-5-5-low   Claude Sonnet 5.5 (Low)\n\
               gemini-4-hydrogen-low\tDuplicate Should Be Ignored\n";

    let models = parse_agy_models_output(raw);
    assert_eq!(models.len(), 3);
    assert_eq!(models[0].id, "gemini-4-hydrogen-low");
    assert_eq!(
        models[0].display_name.as_deref(),
        Some("Gemini 4 Hydrogen (Low)")
    );
    assert_eq!(models[1].id, "gemini-4-carbon-low");
    assert_eq!(models[2].id, "claude-sonnet-5-5-low");
    assert_eq!(
        models[2].display_name.as_deref(),
        Some("Claude Sonnet 5.5 (Low)")
    );
}

#[test]
fn readonly_settings_denies_commands_writes_and_allows_image_root() {
    let root = PathBuf::from("/dev/shm/agy-openai-proxy");
    let raw = build_readonly_settings(&root);
    let parsed: Value = serde_json::from_str(&raw).expect("valid JSON settings");
    let deny = parsed["permissions"]["deny"]
        .as_array()
        .expect("deny array");
    let allow = parsed["permissions"]["allow"]
        .as_array()
        .expect("allow array");

    for expected in [
        "command(*)",
        "write_file(*)",
        "read_url(*)",
        "execute_url(*)",
        "download_url(*)",
        "mcp(*)",
    ] {
        assert!(
            deny.iter().any(|v| v.as_str() == Some(expected)),
            "missing deny rule {expected}"
        );
    }
    assert!(allow
        .iter()
        .any(|v| v.as_str() == Some("read_file(/dev/shm/agy-openai-proxy)")));
}

#[test]
fn image_extractor_decodes_and_cleans_up_on_drop() {
    let root = std::env::temp_dir().join(format!("agy_proxy_unit_{}", uuid::Uuid::new_v4().simple()));
    std::fs::create_dir_all(&root).unwrap();

    let fake_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\xff\xd9";
    let uri = format!("data:image/jpeg;base64,{}", STANDARD.encode(fake_jpg));

    let req_dir;
    {
        let mut ext = ExtractedImages::start(&root, "req_cleanup_test");
        let img = ext
            .add_url(&uri, Some("high".to_string()), 1024 * 1024)
            .expect("decode jpeg");
        assert_eq!(img.bytes, fake_jpg.len());
        assert_eq!(img.mime, "image/jpeg");
        assert!(img.path.ends_with("frame_0.jpg"));
        assert_eq!(std::fs::read(&img.path).unwrap(), fake_jpg);

        let finished = ext.finish();
        req_dir = finished.guard.dir().to_path_buf();
        assert!(req_dir.exists());
    }

    assert!(
        !req_dir.exists(),
        "per-request image dir must be removed automatically on drop"
    );
    let _ = std::fs::remove_dir_all(&root);
}

#[test]
fn image_extractor_rejects_invalid_inputs() {
    let root = std::env::temp_dir().join(format!("agy_proxy_err_{}", uuid::Uuid::new_v4().simple()));
    let mut ext = ExtractedImages::start(&root, "req_err");

    assert!(matches!(
        ext.add_url("https://example.com/cat.jpg", None, 1024),
        Err(ImageDecodeError::UnsupportedUrlFormat)
    ));
    assert!(matches!(
        ext.add_url("data:image/svg+xml;base64,PHN2Zz4=", None, 1024),
        Err(ImageDecodeError::UnsupportedMime(_))
    ));
    assert!(matches!(
        ext.add_url("data:image/jpeg;base64,not!!valid**b64", None, 1024),
        Err(ImageDecodeError::InvalidBase64(_))
    ));
    assert!(matches!(
        ext.add_url("data:image/jpeg;base64,", None, 1024),
        Err(ImageDecodeError::EmptyPayload)
    ));
    let oversized = format!("data:image/jpeg;base64,{}", STANDARD.encode(vec![0u8; 64]));
    assert!(matches!(
        ext.add_url(&oversized, None, 16),
        Err(ImageDecodeError::TooLarge { limit_bytes: 16 })
    ));
}

#[test]
fn finalize_prefers_structured_output_and_strips_fences() {
    let req: ChatCompletionRequest = serde_json::from_value(json!({
        "model": "gemini-4-hydrogen-low",
        "messages": [{"role": "user", "content": "Give action"}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "robot_action",
                "schema": {
                    "type": "object",
                    "properties": { "action": { "type": "string" } },
                    "required": ["action"]
                }
            }
        }
    }))
    .unwrap();

    let root = std::env::temp_dir();
    let (rendered, _imgs) = prepare_prompt_and_images(&req, &root, "req_s1", 1024).unwrap();
    assert!(rendered.json_schema.is_some());
    assert!(!rendered.supports_live_text_deltas());

    let structured = json!({"action": "stop"});
    let out = finalize_output(
        &rendered,
        "Sure! Here you go:\n{\"action\":\"stop\"}\n",
        Some(&structured),
    );
    assert_eq!(out.content.as_deref(), Some("{\"action\":\"stop\"}"));
    assert_eq!(out.finish_reason, "stop");

    // Loose JSON fence stripping for json_object.
    let fenced = "```json\n{\"ok\": true, \"count\": 3}\n```";
    assert_eq!(
        parse_json_loose(fenced),
        Some(json!({"ok": true, "count": 3}))
    );
}

#[test]
fn finalize_extracts_tool_calls_and_applies_stops() {
    let req: ChatCompletionRequest = serde_json::from_value(json!({
        "messages": [{"role": "user", "content": "Stop the arm"}],
        "tools": [{
            "type": "function",
            "function": {
                "name": "move_arm",
                "description": "Move robot arm",
                "parameters": {"type": "object", "properties": {"target": {"type": "string"}}}
            }
        }],
        "tool_choice": "required"
    }))
    .unwrap();

    let (rendered, _imgs) =
        prepare_prompt_and_images(&req, &std::env::temp_dir(), "req_t1", 1024).unwrap();
    assert!(rendered.expect_tool_calls);

    let out = finalize_output(
        &rendered,
        "```json\n{\"tool_calls\":[{\"name\":\"move_arm\",\"arguments\":{\"target\":\"home\"}}]}\n```",
        None,
    );
    assert_eq!(out.finish_reason, "tool_calls");
    assert!(out.content.is_none());
    let calls = out.tool_calls.expect("tool calls extracted");
    assert_eq!(calls.len(), 1);
    assert_eq!(calls[0].function.name, "move_arm");
    assert_eq!(calls[0].function.arguments, "{\"target\":\"home\"}");

    assert_eq!(
        apply_stop_sequences("hello STOP world END", &["END".into(), "STOP".into()]),
        "hello "
    );
}
