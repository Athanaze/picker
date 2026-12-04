# `agy-openai-proxy`

> **Navigation:** [Project Root README](../../../README.md) · [Rust Robot Harness (`robot/`)](../../README.md) · [Raspberry Pi 3B V1.2 Setup & Cross-Deploy](../../pi-setup/README.md)

Ultra-low-overhead, pure-Rust OpenAI-compatible HTTP proxy wrapping the local Antigravity CLI (`agy`) harness (`axum` + `tokio`, zero OpenSSL / C library dependencies).

Designed so the Picker robot closed-loop controller (`picker-server`) — or any standard OpenAI SDK / `curl` client — can call `http://127.0.0.1:8787/v1/chat/completions` using a local `agy` CLI subscription with **$0 API billing** and ~11–66 µs proxy overhead.

---

## Key Features

- **Warm Persistent `stream-json` Worker Pool (`--mode persistent`, default):**
  - Keeps warm `agy --input-format stream-json --output-format stream-json` child processes alive keyed by `(model, effort, json_schema, sandbox)`, eliminating ~1.5 s CLI cold-start overhead on every subsequent robot control tick.
  - Pre-warms a default session at startup (`--prewarm`, enabled by default), automatically respawns stale workers if one dies before responding, rotates sessions after `--max-turns-per-session` with background re-warming, and transparently falls back to `oneshot` `--print` if a binary does not support `--input-format stream-json`.
- **Zero-Leak RAM-Backed Multimodal Frames (`/dev/shm`):**
  - Decodes OpenAI `image_url` base64 data URIs (`image/jpeg`, `image/png`, `image/webp`, `image/gif`, `image/bmp`) straight into `/dev/shm/agy-openai-proxy/<req_id>/frame_N.<ext>` (falling back to OS temp dir if `/dev/shm` is unavailable).
  - Passes `--add-dir` to `agy` and deletes each per-request directory automatically via an RAII `Drop` guard as soon as the turn finishes, times out, or a streaming client disconnects.
- **Strict Read-Only Sandbox (`--sandbox`, enabled by default):**
  - Launches `agy` inside the isolated image root with `--sandbox`, `--disable-slash-commands`, and session-only `--settings` denying `command(*)`, `write_file(*)`, `read_url(*)`, `execute_url(*)`, `download_url(*)`, and `mcp(*)` while allowing `read_file` strictly on the RAM frame root. The LLM can inspect camera frames and never execute shell commands or modify host files.
- **Full OpenAI Compatibility:**
  - `GET /health` — liveness, active mode, `agy_bin`, and live `warm_sessions` count.
  - `GET /v1/models` & `GET /v1/models/{id}` — TTL-cached model list queried from `agy models`.
  - `POST /v1/chat/completions` — string or multimodal content parts, `response_format` (`text`, `json_object`, and `json_schema` mapped directly to `agy --json-schema` preferring clean `structured_output`), optional client-side `tools` / `tool_choice` structured fallback, `stop` sequences, `max_tokens`, and both standard JSON (`stream: false`) and true incremental SSE (`stream: true` + `stream_options.include_usage`) responses.
- **Per-Request Latency Observability:**
  - Logs `decode_us`, `proxy_overhead_us`, `spawn_ms`, `agy_turn_ms`, and `total_ms` on every turn, and attaches `X-Proxy-Overhead-Us`, `X-Agy-Decode-Us`, `X-Agy-Turn-Ms`, `X-Agy-Spawn-Ms`, `X-Agy-Mode`, and `X-Agy-Session-Reused` HTTP headers.

---

## Quick Start

### 1. Build & Run

Ensure you have signed in once with the local `agy` CLI (`agy models` should list your available models), then start the proxy:

```bash
cd robot
cargo run --release -p agy-openai-proxy -- \
  --listen 127.0.0.1:8787 \
  --agy-bin agy \
  --default-model gemini-4-hydrogen-low \
  --effort low \
  --mode persistent \
  --sandbox \
  --timeout-secs 60
```

To point `picker-server` at the local proxy:

```bash
picker-server --llm-endpoint http://127.0.0.1:8787/v1 --llm-model gemini-4-hydrogen-low
```

### 2. CLI Flags & Environment Variables

| Flag | Env Var | Default | Description |
| --- | --- | --- | --- |
| `--listen` | `AGY_PROXY_LISTEN` | `127.0.0.1:8787` | Bind address (`host:port`) |
| `--agy-bin` | `AGY_PROXY_AGY_BIN` | `agy` | Path or executable name of `agy` |
| `--default-model` | `AGY_PROXY_DEFAULT_MODEL` | `gemini-4-hydrogen-low` | Default model when omitted or `"default"` |
| `--force-default-model` | `AGY_PROXY_FORCE_DEFAULT_MODEL` | `false` | Override incoming request `model` with `--default-model` |
| `--effort` | `AGY_PROXY_EFFORT` | `low` | Reasoning effort (`low\|medium\|high\|xhigh\|max`) |
| `--mode` | `AGY_PROXY_MODE` | `persistent` | `persistent` (`stream-json` pool) or `oneshot` (`--print`) |
| `--timeout-secs` | `AGY_PROXY_TIMEOUT_SECS` | `60` | Per-turn timeout (`504 Gateway Timeout` on expiry) |
| `--sandbox[=true\|false]` | `AGY_PROXY_SANDBOX` | `true` | Enable `--sandbox` + read-only `--settings` deny rules |
| `--image-dir` | `AGY_PROXY_IMAGE_DIR` | `/dev/shm/agy-openai-proxy` | RAM-backed staging root for base64 images |
| `--max-warm-sessions` | `AGY_PROXY_MAX_WARM_SESSIONS` | `4` | Max idle persistent `agy` workers retained |
| `--max-turns-per-session` | `AGY_PROXY_MAX_TURNS_PER_SESSION` | `24` | Turns before session rotation (`0` unlimited, `1` stateless standby) |
| `--prewarm[=true\|false]` | `AGY_PROXY_PREWARM` | `true` | Pre-warm one default persistent session on startup |
| `--model-cache-secs` | `AGY_PROXY_MODEL_CACHE_SECS` | `300` | Cache TTL for `GET /v1/models` |
| `--max-image-bytes` | `AGY_PROXY_MAX_IMAGE_BYTES` | `20971520` | Max decoded bytes per image attachment (20 MiB) |

---

## `curl` Examples

### Health Check

```bash
curl -s http://127.0.0.1:8787/health | jq
```

### List Available Models

```bash
curl -s http://127.0.0.1:8787/v1/models | jq '.data[].id'
```

### Fast Plain-Text Completion

```bash
curl -i -s http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gemini-4-hydrogen-low",
    "messages": [
      {"role": "user", "content": "Reply with ONLY the word PONG"}
    ]
  }'
```

### Structured Robot Action JSON (`json_schema` → `agy --json-schema`)

```bash
curl -s http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gemini-4-hydrogen-low",
    "messages": [
      {"role": "system", "content": "You are the picker robot planner. Obey safety rules."},
      {"role": "user", "content": "Sensor state: imu_crash_latched=true, fsr_mn=[0,0,0,0]. Choose immediate action."}
    ],
    "response_format": {
      "type": "json_schema",
      "json_schema": {
        "name": "robot_action",
        "strict": true,
        "schema": {
          "type": "object",
          "properties": {
            "action": {"type": "string", "enum": ["MoveArm", "SetHand", "SetRover", "Stop", "Wait"]},
            "target_label": {"type": "string"},
            "confidence": {"type": "number"},
            "reason": {"type": "string"}
          },
          "required": ["action", "target_label", "confidence", "reason"]
        }
      }
    }
  }' | jq -r '.choices[0].message.content' | jq
```

### Multimodal Base64 JPEG Frame + Structured Output

```bash
FRAME_B64=$(base64 -w0 frame.jpg)
curl -s http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d "{
    \"model\": \"gemini-4-hydrogen-low\",
    \"messages\": [{
      \"role\": \"user\",
      \"content\": [
        {\"type\": \"text\", \"text\": \"Describe the target object visible in this camera frame.\"},
        {\"type\": \"image_url\", \"image_url\": {\"url\": \"data:image/jpeg;base64,${FRAME_B64}\", \"detail\": \"low\"}}
      ]
    }]
  }" | jq -r '.choices[0].message.content'
```

### Live SSE Streaming (`stream: true`)

```bash
curl -N -s http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gemini-4-hydrogen-low",
    "stream": true,
    "stream_options": {"include_usage": true},
    "messages": [{"role": "user", "content": "Count from 1 to 3 separated by commas."}]
  }'
```

---

## Measured Live Latency (`gemini-4-hydrogen-low`, `--effort low`, `--sandbox`)

Measured end-to-end over localhost HTTP against the live local `agy` binary:

| Scenario | Mode | Session Reused | Spawn (`ms`) | `agy` Turn (`ms`) | Proxy Overhead (`µs`) | Total Wall (`ms`) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Text (`PONG`) | `oneshot` (`--print`) | `false` | — | 2,882 | 13 | **2,884** |
| Text (`PONG`) | `persistent` (cold) | `false` | 1,567 | 1,798 | 15 | **3,368** |
| Text (`READY`) | `persistent` (warm) | `true` | 0 | 1,264 | 11 | **1,266** |
| Robot `json_schema` | `persistent` (cold) | `false` | 1,428 | 5,255 | 15 | **6,685** |
| Robot `json_schema` | `persistent` (warm) | `true` | 0 | 2,886 | 15 | **2,887** |
| Multimodal PNG + `json_schema` | `persistent` (warm) | `true` | 0 | 4,257 | 66 (`39 µs` decode) | **4,258** |

Warm persistent `stream-json` sessions cut text latency by **2.3× vs oneshot** (and **2.7× vs cold**) and cut structured robot `json_schema` latency by **2.3×** while keeping proxy CPU/IO overhead under **70 µs**.

---

## Testing

```bash
cd robot
cargo test -p agy-openai-proxy
cargo clippy -p agy-openai-proxy --all-targets -- -D warnings
```

The automated test suite (`6` unit tests + `10` HTTP integration tests using a fast self-contained mock `agy` binary) verifies `/health`, `/v1/models`, warm persistent session reuse + delta token usage, base64 JPEG/PNG extraction + `/dev/shm` cleanup on completion and timeout, `--json-schema` structured output extraction, `json_object` fence stripping, client-side `tools`/`tool_calls`, live SSE streaming (text + structured JSON), `oneshot` mode, automatic stale-worker respawn, automatic `oneshot` fallback, `504` timeout handling, and OpenAI error propagation.
