#!/usr/bin/env node
// Real Model Context Protocol (MCP) JSON-RPC 2.0 Server over stdio.
// Exposes the 11 zero-cheat raspberry-harvesting robotic harness tools and forwards
// every tool call through the Recording Proxy Gateway (ROBOT_PROXY_URL, default http://127.0.0.1:8787).
//
// Supports both standard MCP newline-delimited JSON-RPC framing (default) and
// Content-Length header framing transparently. All logs go strictly to stderr.

import fs from 'node:fs';
import {
  ROBOT_MCP_TOOLS,
  ROBOT_TOOL_MAP,
  buildRobotSpec,
} from './tools-spec.mjs';

const SERVER_INFO = {
  name: 'raspberry-harvest-robot-mcp',
  version: '1.0.0',
};
const DEFAULT_PROTOCOL_VERSION = '2024-11-05';

function resolveProxyUrl(argv) {
  let proxyUrl = process.env.ROBOT_PROXY_URL || 'http://127.0.0.1:8787';
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--proxy' && argv[i + 1]) {
      proxyUrl = argv[++i];
    } else if (a.startsWith('--proxy=')) {
      proxyUrl = a.slice('--proxy='.length);
    }
  }
  return proxyUrl.replace(/\/+$/, '');
}

const PROXY_URL = resolveProxyUrl(process.argv.slice(2));

/**
 * Pilot spec (instructions + tool descriptions) of the sensor profile the proxy runs (GET /spec/profile). The first
 * request (`initialize`) waits up to $ROBOT_PROXY_WAIT_MS (default 15 s) for a proxy that is still starting; only
 * when none answers does it fall back to $ROBOT_SENSOR_PROFILE / $ROBOT_EXTRA_SENSORS (default: the historical full
 * spec), with a warning. The spec actually served is remembered (`servedSpec`): once the proxy answers with a
 * different profile, the tool list is re-announced (notifications/tools/list_changed) and the next tool result carries
 * the proxy's documentation, so a pilot never keeps acting on a sensor description it does not receive (an MCP
 * server started before a realistic proxy served the full-profile instructions, review). Tool names and input
 * schemas are the same in every profile.
 */
const PROXY_SPEC_WAIT_MS = Math.max(0, Number(process.env.ROBOT_PROXY_WAIT_MS ?? 15000) || 0);
let proxySpec = null;
let servedSpec = null;
/** The proxy's documentation is owed to the pilot (it was served another profile's spec) */
let specCorrectionPending = false;

async function fetchProxySpec(timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${PROXY_URL}/spec/profile`, { signal: controller.signal });
    if (!res.ok) return null;
    const data = await res.json();
    if (data && data.ok && typeof data.text === 'string' && Array.isArray(data.tools)) {
      return { text: data.text, tools: data.tools, profile: String(data.sensorProfile), specHash: String(data.specHash) };
    }
  } catch {
    // not reachable (yet)
  } finally {
    clearTimeout(timer);
  }
  return null;
}

function localFallbackSpec() {
  const extras = String(process.env.ROBOT_EXTRA_SENSORS || '')
    .split(',')
    .map((x) => x.trim())
    .filter(Boolean);
  const spec = buildRobotSpec({ profile: process.env.ROBOT_SENSOR_PROFILE || 'full', extraSensors: extras });
  return { text: spec.text, tools: spec.tools, profile: spec.profile ?? (process.env.ROBOT_SENSOR_PROFILE || 'full'), specHash: spec.specHash };
}

/** Records the proxy's spec; returns true when it differs from the one already served to the pilot */
function adoptProxySpec(spec) {
  const first = proxySpec === null;
  proxySpec = spec;
  if (first) process.stderr.write(`[mcp-server] sensor profile from proxy: ${spec.profile} (specHash ${spec.specHash})\n`);
  if (servedSpec && servedSpec.specHash !== spec.specHash) {
    process.stderr.write(
      `[mcp-server] WARNING: the pilot was given the '${servedSpec.profile}' spec (specHash ${servedSpec.specHash}) but the proxy runs ` +
        `'${spec.profile}' (specHash ${spec.specHash}); re-announcing the tools and sending the proxy's documentation with the next tool result\n`,
    );
    servedSpec = spec;
    specCorrectionPending = true;
    writeMessage({ jsonrpc: '2.0', method: 'notifications/tools/list_changed' });
    return true;
  }
  return false;
}

/** Spec for initialize / tools/list (waits for a starting proxy on the first call); marks it as served */
async function getPilotSpec(waitMs = 0) {
  if (proxySpec) {
    servedSpec ??= proxySpec;
    return proxySpec;
  }
  const t0 = Date.now();
  for (;;) {
    const spec = await fetchProxySpec(4000);
    if (spec) {
      adoptProxySpec(spec);
      servedSpec ??= spec;
      return spec;
    }
    if (Date.now() - t0 >= waitMs) break;
    await new Promise((r) => setTimeout(r, 300));
  }
  const fb = localFallbackSpec();
  if (!servedSpec) {
    process.stderr.write(
      `[mcp-server] WARNING: no proxy answered at ${PROXY_URL}/spec/profile within ${waitMs} ms; serving the local '${fb.profile}' spec ` +
        `($ROBOT_SENSOR_PROFILE / $ROBOT_EXTRA_SENSORS). It is corrected once the proxy answers with another profile.\n`,
    );
    servedSpec = fb;
  }
  return servedSpec;
}

/** Before a tool call: learn the proxy's profile if not known yet (a proxy started after initialize) */
async function refreshProxySpec() {
  if (proxySpec) return;
  const spec = await fetchProxySpec(4000);
  if (spec) adoptProxySpec(spec);
}

// Track framing style based on incoming client traffic ('jsonl' = MCP stdio default, 'lsp' = Content-Length)
let responseFraming = 'jsonl';

function writeMessage(msg) {
  const json = JSON.stringify(msg);
  if (responseFraming === 'lsp') {
    const byteLen = Buffer.byteLength(json, 'utf8');
    process.stdout.write(`Content-Length: ${byteLen}\r\n\r\n${json}`);
  } else {
    process.stdout.write(`${json}\n`);
  }
}

function sendResult(id, result) {
  writeMessage({
    jsonrpc: '2.0',
    id,
    result,
  });
}

function sendError(id, code, message, data) {
  const err = { code, message };
  if (data !== undefined) err.data = data;
  writeMessage({
    jsonrpc: '2.0',
    id: id ?? null,
    error: err,
  });
}

async function callProxyTool(toolName, args) {
  const url = `${PROXY_URL}/tool/${encodeURIComponent(toolName)}`;
  let res;
  try {
    res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(args ?? {}),
    });
  } catch (err) {
    return {
      isError: true,
      content: [
        {
          type: 'text',
          text: JSON.stringify(
            {
              ok: false,
              error: `Failed to reach Recording Proxy Gateway at ${url}: ${err instanceof Error ? err.message : String(err)}`,
              hint: 'Ensure proxy/proxy-server.mjs is running and reachable at ROBOT_PROXY_URL.',
            },
            null,
            2,
          ),
        },
      ],
    };
  }

  let data;
  try {
    data = await res.json();
  } catch {
    const text = await res.text().catch(() => '');
    return {
      isError: true,
      content: [
        {
          type: 'text',
          text: JSON.stringify(
            {
              ok: false,
              status: res.status,
              error: `Non-JSON response from proxy: ${text.slice(0, 400)}`,
            },
            null,
            2,
          ),
        },
      ],
    };
  }

  const content = [
    {
      type: 'text',
      text: JSON.stringify(data, null, 2),
    },
  ];

  // Attach inline PNG image blocks for any optical frames captured by the proxy
  if (data && data.imageFiles && typeof data.imageFiles === 'object') {
    for (const [camId, absPath] of Object.entries(data.imageFiles)) {
      if (typeof absPath !== 'string') continue;
      try {
        if (fs.existsSync(absPath)) {
          const bytes = fs.readFileSync(absPath);
          const mimeType = absPath.toLowerCase().endsWith('.jpg') || absPath.toLowerCase().endsWith('.jpeg')
            ? 'image/jpeg'
            : 'image/png';
          content.push({
            type: 'text',
            text: `[Optical Camera: ${camId}] file=${absPath}`,
          });
          content.push({
            type: 'image',
            data: bytes.toString('base64'),
            mimeType,
          });
        }
      } catch (err) {
        process.stderr.write(`[mcp-server] Warning: could not read captured frame ${absPath}: ${err.message}\n`);
      }
    }
  }

  return {
    content,
    isError: !res.ok || data?.ok === false,
  };
}

async function handleJsonRpcMessage(msg) {
  if (!msg || typeof msg !== 'object') {
    sendError(null, -32600, 'Invalid Request');
    return;
  }

  const hasId = Object.prototype.hasOwnProperty.call(msg, 'id') && msg.id !== undefined;
  const method = msg.method;

  // JSON-RPC Notification (no id): never send a response
  if (!hasId) {
    if (method === 'notifications/initialized' || method === 'initialized') {
      return;
    }
    return;
  }

  if (typeof method !== 'string') {
    sendError(msg.id, -32600, 'Invalid Request: missing method');
    return;
  }

  try {
    switch (method) {
      case 'initialize': {
        const clientVersion =
          typeof msg.params?.protocolVersion === 'string'
            ? msg.params.protocolVersion
            : DEFAULT_PROTOCOL_VERSION;
        sendResult(msg.id, {
          protocolVersion: clientVersion,
          capabilities: {
            tools: {
              // (re-announced when a proxy started after initialize runs another sensor profile)
              listChanged: true,
            },
          },
          serverInfo: SERVER_INFO,
          instructions: (await getPilotSpec(PROXY_SPEC_WAIT_MS)).text,
        });
        return;
      }

      case 'ping': {
        sendResult(msg.id, {});
        return;
      }

      case 'tools/list': {
        sendResult(msg.id, {
          tools: (await getPilotSpec()).tools,
        });
        return;
      }

      case 'tools/call': {
        const name = msg.params?.name;
        const args = msg.params?.arguments ?? {};
        if (typeof name !== 'string' || !ROBOT_TOOL_MAP.has(name)) {
          sendError(msg.id, -32602, `Unknown tool: ${String(name)}`, {
            availableTools: ROBOT_MCP_TOOLS.map((t) => t.name),
          });
          return;
        }
        if (args !== null && typeof args !== 'object') {
          sendError(msg.id, -32602, 'Tool arguments must be a JSON object');
          return;
        }
        await refreshProxySpec();
        const toolResult = await callProxyTool(name, args);
        if (specCorrectionPending && proxySpec) {
          // The pilot was documented another sensor profile at initialize: the proxy's documentation, once
          specCorrectionPending = false;
          toolResult.content.unshift({
            type: 'text',
            text:
              `NOTE: the robot's sensor profile is '${proxySpec.profile}'; the documentation you received at initialize was for ` +
              `another profile and does not describe the fields you receive. The correct documentation:\n\n${proxySpec.text}`,
          });
        }
        sendResult(msg.id, toolResult);
        return;
      }

      case 'resources/list': {
        sendResult(msg.id, { resources: [] });
        return;
      }

      case 'prompts/list': {
        sendResult(msg.id, { prompts: [] });
        return;
      }

      default: {
        sendError(msg.id, -32601, `Method not found: ${method}`);
        return;
      }
    }
  } catch (err) {
    sendError(msg.id, -32603, err instanceof Error ? err.message : String(err));
  }
}

// Stream parser supporting both newline-delimited JSON-RPC and Content-Length framed JSON-RPC
let inputBuffer = Buffer.alloc(0);
let processingChain = Promise.resolve();

function enqueueRawJson(rawText) {
  const trimmed = rawText.trim();
  if (!trimmed) return;
  processingChain = processingChain.then(async () => {
    let parsed;
    try {
      parsed = JSON.parse(trimmed);
    } catch (err) {
      sendError(null, -32700, `Parse error: ${err instanceof Error ? err.message : String(err)}`);
      return;
    }
    if (Array.isArray(parsed)) {
      for (const item of parsed) {
        await handleJsonRpcMessage(item);
      }
    } else {
      await handleJsonRpcMessage(parsed);
    }
  });
}

function drainBuffer() {
  while (inputBuffer.length > 0) {
    // Skip leading whitespace/empty lines when checking framing
    let lead = 0;
    while (lead < inputBuffer.length && (inputBuffer[lead] === 0x0d || inputBuffer[lead] === 0x0a)) {
      lead++;
    }
    if (lead > 0) {
      inputBuffer = inputBuffer.subarray(lead);
      if (inputBuffer.length === 0) return;
    }

    // Detect Content-Length header framing
    const prefix = inputBuffer.subarray(0, Math.min(32, inputBuffer.length)).toString('ascii');
    if (/^Content-Length\s*:/i.test(prefix)) {
      responseFraming = 'lsp';
      const sepIdx = inputBuffer.indexOf('\r\n\r\n');
      const sepLen = sepIdx !== -1 ? 4 : 2;
      const headerEnd = sepIdx !== -1 ? sepIdx : inputBuffer.indexOf('\n\n');
      if (headerEnd === -1) return; // Need more header bytes

      const headerStr = inputBuffer.subarray(0, headerEnd).toString('ascii');
      const match = /Content-Length\s*:\s*(\d+)/i.exec(headerStr);
      if (!match) {
        sendError(null, -32700, 'Malformed Content-Length header');
        inputBuffer = inputBuffer.subarray(headerEnd + sepLen);
        continue;
      }
      const contentLen = Number(match[1]);
      const bodyStart = headerEnd + sepLen;
      if (inputBuffer.length < bodyStart + contentLen) return; // Wait for full body

      const bodyText = inputBuffer.subarray(bodyStart, bodyStart + contentLen).toString('utf8');
      inputBuffer = inputBuffer.subarray(bodyStart + contentLen);
      enqueueRawJson(bodyText);
      continue;
    }

    // Standard MCP newline-delimited JSON-RPC framing
    const nlIdx = inputBuffer.indexOf(0x0a);
    if (nlIdx === -1) return; // Wait for newline
    responseFraming = 'jsonl';
    const line = inputBuffer.subarray(0, nlIdx).toString('utf8');
    inputBuffer = inputBuffer.subarray(nlIdx + 1);
    enqueueRawJson(line);
  }
}

process.stdin.on('data', (chunk) => {
  inputBuffer = Buffer.concat([inputBuffer, chunk]);
  drainBuffer();
});

process.stdin.on('end', () => {
  if (inputBuffer.length > 0) {
    enqueueRawJson(inputBuffer.toString('utf8'));
    inputBuffer = Buffer.alloc(0);
  }
  processingChain.finally(() => {
    // Wait until stdout completely flushes large inline PNG JSON-RPC responses before exiting
    if (process.stdout.writableEnded) {
      process.exit(0);
    } else {
      process.stdout.end(() => {
        process.exit(0);
      });
    }
  });
});

process.stdin.resume();
process.stderr.write(`[mcp-server] Ready (stdio JSON-RPC 2.0, tools=${ROBOT_MCP_TOOLS.length}, proxy=${PROXY_URL})\n`);
