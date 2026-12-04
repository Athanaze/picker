use serde_json::{json, Value};
use uuid::Uuid;

use crate::images::{DecodedImage, ExtractedImages, ImageDecodeError};
use crate::openai::{
    ChatCompletionRequest, ContentPart, MessageContent, ResponseFormat, ToolCall, ToolCallFunction,
    ToolChoice, ToolDefinition,
};

/// Rendered prompt + structured output directives ready to send to `agy`.
#[derive(Debug, Clone)]
pub struct RenderedPrompt {
    pub prompt: String,
    /// Compact JSON schema string forwarded to `agy --json-schema`, if requested.
    pub json_schema: Option<String>,
    /// True when `response_format` is `json_object` (free-form JSON object without fixed properties).
    pub expect_json_object: bool,
    /// True when OpenAI `tools` were supplied and tool-call JSON extraction is active.
    pub expect_tool_calls: bool,
    /// Optional stop sequences to truncate generated text on.
    pub stop_sequences: Vec<String>,
}

impl RenderedPrompt {
    /// Whether raw incremental `text_delta` chunks can be streamed verbatim to SSE clients.
    /// Structured JSON / tool-call modes buffer until the terminal `result` so `structured_output`
    /// or parsed `tool_calls` can be emitted cleanly without prose preambles or markdown fences.
    pub fn supports_live_text_deltas(&self) -> bool {
        self.json_schema.is_none()
            && !self.expect_json_object
            && !self.expect_tool_calls
            && self.stop_sequences.is_empty()
    }
}

/// Post-processed assistant turn ready to serialize into an OpenAI completion response.
#[derive(Debug, Clone)]
pub struct FinalizedOutput {
    pub content: Option<String>,
    pub tool_calls: Option<Vec<ToolCall>>,
    pub finish_reason: String,
}

/// Decode any base64 images from `req.messages` into RAM tmpfs and render the `agy` prompt.
pub fn prepare_prompt_and_images(
    req: &ChatCompletionRequest,
    image_root: &std::path::Path,
    request_id: &str,
    max_image_bytes: usize,
) -> Result<(RenderedPrompt, ExtractedImages), ImageDecodeError> {
    let mut extractor = ExtractedImages::start(image_root, request_id);
    let mut rendered_messages: Vec<(String, String)> = Vec::with_capacity(req.messages.len());

    for msg in &req.messages {
        let mut text_segments: Vec<String> = Vec::new();
        if let Some(content) = &msg.content {
            match content {
                MessageContent::Text(s) => {
                    if !s.is_empty() {
                        text_segments.push(s.clone());
                    }
                }
                MessageContent::Parts(parts) => {
                    for part in parts {
                        match part {
                            ContentPart::Text { text } | ContentPart::InputText { text } => {
                                if !text.is_empty() {
                                    text_segments.push(text.clone());
                                }
                            }
                            ContentPart::ImageUrl { image_url } => {
                                let decoded = extractor.add_url(
                                    image_url.url(),
                                    image_url.detail().map(str::to_string),
                                    max_image_bytes,
                                )?;
                                text_segments.push(format_image_marker(&decoded));
                            }
                            ContentPart::Unsupported => {}
                        }
                    }
                }
            }
        }

        if let Some(calls) = &msg.tool_calls {
            if !calls.is_empty() {
                if let Ok(serialized) = serde_json::to_string(calls) {
                    text_segments.push(format!("[TOOL_CALLS] {serialized}"));
                }
            }
        }

        let role_label = build_role_label(
            &msg.role,
            msg.name.as_deref(),
            msg.tool_call_id.as_deref(),
        );
        rendered_messages.push((role_label, text_segments.join("\n")));
    }

    let extracted = extractor.finish();

    // Determine response_format & tools directives.
    let mut json_schema: Option<String> = None;
    let mut expect_json_object = false;
    let mut extra_directives: Vec<String> = Vec::new();

    match &req.response_format {
        Some(ResponseFormat::JsonSchema { json_schema: spec }) => {
            let schema_str = serde_json::to_string(&spec.schema)
                .unwrap_or_else(|_| "{}".to_string());
            json_schema = Some(schema_str);
            if let Some(desc) = &spec.description {
                extra_directives.push(format!(
                    "Return ONLY valid JSON conforming to schema `{}` ({desc}).",
                    spec.name
                ));
            } else {
                extra_directives.push(format!(
                    "Return ONLY valid JSON conforming to schema `{}`.",
                    spec.name
                ));
            }
        }
        Some(ResponseFormat::JsonObject) => {
            expect_json_object = true;
            extra_directives.push(
                "Return ONLY a single valid JSON object with no markdown code fences and no extra text."
                    .to_string(),
            );
        }
        Some(ResponseFormat::Text) | None => {}
    }

    let tools_active = req
        .tools
        .as_ref()
        .filter(|t| !t.is_empty())
        .filter(|_| !matches!(&req.tool_choice, Some(ToolChoice::Mode(m)) if m.eq_ignore_ascii_case("none")));

    let mut expect_tool_calls = false;
    if let Some(tools) = tools_active {
        expect_tool_calls = true;
        extra_directives.push(build_tools_directive(tools, req.tool_choice.as_ref()));
    }

    if !extracted.images.is_empty() {
        let mut lines = vec![
            "Attached image file(s) are available on local disk (read-only):".to_string(),
        ];
        for img in &extracted.images {
            let detail_note = img
                .detail
                .as_deref()
                .map(|d| format!(", detail={d}"))
                .unwrap_or_default();
            lines.push(format!(
                "- Image #{}: {} ({}, {} bytes{detail_note})",
                img.index,
                img.path.display(),
                img.mime,
                img.bytes
            ));
        }
        lines.push(
            "Inspect EVERY attached image path above using your file reader tool (read_file) before answering. Do not execute shell commands or write files."
                .to_string(),
        );
        extra_directives.push(lines.join("\n"));
    }

    if let Some(max_tok) = req.effective_max_tokens() {
        if max_tok <= 256 {
            extra_directives.push(format!(
                "Keep your response concise (target <= {max_tok} tokens)."
            ));
        }
    }

    let body = if rendered_messages.len() == 1
        && req.messages[0].role.eq_ignore_ascii_case("user")
        && extra_directives.is_empty()
    {
        rendered_messages[0].1.clone()
    } else {
        let mut out = String::new();
        for (i, (label, text)) in rendered_messages.iter().enumerate() {
            if i > 0 {
                out.push_str("\n\n");
            }
            out.push('[');
            out.push_str(label);
            out.push_str("]\n");
            out.push_str(text);
        }
        if !extra_directives.is_empty() {
            if !out.is_empty() {
                out.push_str("\n\n");
            }
            out.push_str("[INSTRUCTIONS]\n");
            out.push_str(&extra_directives.join("\n\n"));
        }
        out
    };

    Ok((
        RenderedPrompt {
            prompt: body,
            json_schema,
            expect_json_object,
            expect_tool_calls,
            stop_sequences: req.stop_sequences(),
        },
        extracted,
    ))
}

fn format_image_marker(img: &DecodedImage) -> String {
    format!(
        "[Attached Image #{}: {}]",
        img.index,
        img.path.display()
    )
}

fn build_role_label(role: &str, name: Option<&str>, tool_call_id: Option<&str>) -> String {
    let upper = role.to_ascii_uppercase();
    match (name, tool_call_id) {
        (Some(n), Some(id)) => format!("{upper} name={n} tool_call_id={id}"),
        (Some(n), None) => format!("{upper} name={n}"),
        (None, Some(id)) => format!("{upper} tool_call_id={id}"),
        (None, None) => upper,
    }
}

fn build_tools_directive(tools: &[ToolDefinition], choice: Option<&ToolChoice>) -> String {
    let tool_specs: Vec<Value> = tools
        .iter()
        .map(|t| {
            json!({
                "name": t.function.name,
                "description": t.function.description,
                "parameters": t.function.parameters,
            })
        })
        .collect();
    let specs_json = serde_json::to_string(&tool_specs).unwrap_or_else(|_| "[]".to_string());

    let mode_rule = match choice {
        Some(ToolChoice::Named { function, .. }) => format!(
            "You MUST call the function `{}` by responding ONLY with JSON: {{\"tool_calls\":[{{\"name\":\"{}\",\"arguments\":{{...}}}}]}}.",
            function.name, function.name
        ),
        Some(ToolChoice::Mode(m)) if m.eq_ignore_ascii_case("required") => {
            "You MUST invoke at least one tool by responding ONLY with JSON: {\"tool_calls\":[{\"name\":\"<tool_name>\",\"arguments\":{...}}]}."
                .to_string()
        }
        _ => {
            "If calling tool(s), respond ONLY with JSON: {\"tool_calls\":[{\"name\":\"<tool_name>\",\"arguments\":{...}}]}. Otherwise respond normally (or with {\"content\":\"...\"})."
                .to_string()
        }
    };

    format!("Available client-side function tools (do NOT execute shell commands for these; return structured tool calls instead):\n{specs_json}\n{mode_rule}")
}

/// Post-process raw `agy` turn output into an OpenAI-compliant `FinalizedOutput`.
pub fn finalize_output(
    rendered: &RenderedPrompt,
    raw_text: &str,
    structured_output: Option<&Value>,
) -> FinalizedOutput {
    // 1. If `--json-schema` produced `structured_output`, prefer it verbatim so no
    //    prose preamble ever contaminates strict JSON responses.
    if rendered.json_schema.is_some() {
        if let Some(val) = structured_output.filter(|v| !v.is_null()) {
            let serialized = serde_json::to_string(val).unwrap_or_else(|_| raw_text.to_string());
            return FinalizedOutput {
                content: Some(serialized),
                tool_calls: None,
                finish_reason: "stop".to_string(),
            };
        }
    }

    let trimmed = raw_text.trim();

    // 2. Optional client-side tool_calls extraction.
    if rendered.expect_tool_calls {
        if let Some(parsed) = parse_json_loose(trimmed) {
            if let Some(calls) = extract_tool_calls(&parsed) {
                if !calls.is_empty() {
                    return FinalizedOutput {
                        content: None,
                        tool_calls: Some(calls),
                        finish_reason: "tool_calls".to_string(),
                    };
                }
            }
            if let Some(content) = parsed.get("content").and_then(Value::as_str) {
                let text = apply_stop_sequences(content, &rendered.stop_sequences);
                return FinalizedOutput {
                    content: Some(text),
                    tool_calls: None,
                    finish_reason: "stop".to_string(),
                };
            }
        }
    }

    // 3. `json_object` (or `json_schema` fallback when `structured_output` was absent):
    //    strip any accidental markdown fences and normalize cleanly.
    if rendered.expect_json_object || rendered.json_schema.is_some() {
        if let Some(val) = parse_json_loose(trimmed) {
            let serialized = serde_json::to_string(&val).unwrap_or_else(|_| trimmed.to_string());
            return FinalizedOutput {
                content: Some(serialized),
                tool_calls: None,
                finish_reason: "stop".to_string(),
            };
        }
    }

    // 4. Plain text response with optional stop-sequence truncation.
    let text = apply_stop_sequences(raw_text, &rendered.stop_sequences);
    FinalizedOutput {
        content: Some(text),
        tool_calls: None,
        finish_reason: "stop".to_string(),
    }
}

/// Strip markdown code fences (```` ```json ... ``` ````) and attempt to parse valid JSON,
/// also handling leading/trailing prose surrounding a single `{...}` object.
pub fn parse_json_loose(input: &str) -> Option<Value> {
    let stripped = strip_markdown_fences(input).trim();
    if let Ok(v) = serde_json::from_str::<Value>(stripped) {
        return Some(v);
    }

    // Try extracting the outermost JSON object or array if prose wrapped it.
    if let (Some(start), Some(end)) = (stripped.find('{'), stripped.rfind('}')) {
        if start < end {
            if let Ok(v) = serde_json::from_str::<Value>(&stripped[start..=end]) {
                return Some(v);
            }
        }
    }
    None
}

fn strip_markdown_fences(input: &str) -> &str {
    let s = input.trim();
    if let Some(rest) = s.strip_prefix("```") {
        let after_lang = match rest.find('\n') {
            Some(idx) => &rest[idx + 1..],
            None => rest,
        };
        if let Some(body) = after_lang.trim_end().strip_suffix("```") {
            return body.trim();
        }
    }
    s
}

fn extract_tool_calls(val: &Value) -> Option<Vec<ToolCall>> {
    let arr = val.get("tool_calls")?.as_array()?;
    let mut calls = Vec::with_capacity(arr.len());
    for item in arr {
        let (name, args_val) = if let Some(func) = item.get("function") {
            let name = func.get("name")?.as_str()?;
            let args = func.get("arguments").cloned().unwrap_or_else(|| json!({}));
            (name, args)
        } else {
            let name = item.get("name")?.as_str()?;
            let args = item.get("arguments").cloned().unwrap_or_else(|| json!({}));
            (name, args)
        };

        let arguments = match args_val {
            Value::String(s) => s,
            other => serde_json::to_string(&other).unwrap_or_else(|_| "{}".to_string()),
        };

        let id = item
            .get("id")
            .and_then(Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| format!("call_{}", Uuid::new_v4().simple()));

        calls.push(ToolCall {
            id,
            kind: "function".to_string(),
            function: ToolCallFunction {
                name: name.to_string(),
                arguments,
            },
        });
    }
    Some(calls)
}

pub fn apply_stop_sequences(text: &str, stops: &[String]) -> String {
    if stops.is_empty() {
        return text.to_string();
    }
    let mut earliest: Option<usize> = None;
    for stop in stops {
        if stop.is_empty() {
            continue;
        }
        if let Some(pos) = text.find(stop.as_str()) {
            earliest = Some(match earliest {
                Some(cur) => cur.min(pos),
                None => pos,
            });
        }
    }
    match earliest {
        Some(idx) => text[..idx].to_string(),
        None => text.to_string(),
    }
}
