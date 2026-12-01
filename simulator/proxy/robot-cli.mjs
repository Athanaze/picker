#!/usr/bin/env node
// Pilot & Trace CLI wrapper for the Recording Proxy Gateway.
// Usage:
//   node proxy/robot-cli.mjs spec [--json]
//   node proxy/robot-cli.mjs health [--proxy http://127.0.0.1:8787]
//   node proxy/robot-cli.mjs start --title "..." --weather golden_hour --platform quadruped --seed 42 --pilot "..." --prompt "..."
//   node proxy/robot-cli.mjs tool observe ['{"cameras":["wrist","mast"]}']
//   node proxy/robot-cli.mjs tool <name> '<json-args>'
//   node proxy/robot-cli.mjs stop [--summary "..."] [--status completed|aborted]
//   node proxy/robot-cli.mjs list [--json]
//   node proxy/robot-cli.mjs inspect <traceId> [--json]
//   node proxy/robot-cli.mjs delete <traceId> [--local]   (--local: only if no proxy answers; deletes from public/traces)
//
// Recorded traces contain hidden ground truth (every berry pose/state per keyframe, cane deformation,
// pick/bruise/quality stats). `list` and `inspect` are oracle-free by default; the full data needs an
// explicit `--oracle` flag (or ROBOT_CLI_ORACLE=1) and is for offline analysis only, never for pilots.

import fs from 'node:fs';
import path from 'node:path';
import {
  ROBOT_TOOL_MAP,
  buildRobotSpec,
} from './tools-spec.mjs';
import { redactTraceForPilot } from './oracle-firewall.mjs';

const PROJECT_ROOT = path.resolve(import.meta.dirname, '..');
const TRACES_DIR = path.join(PROJECT_ROOT, 'public', 'traces');
const INDEX_PATH = path.join(TRACES_DIR, 'index.json');

function extractGlobalFlags(rawArgs) {
  let proxyUrl = process.env.ROBOT_PROXY_URL || 'http://127.0.0.1:8787';
  let oracle = process.env.ROBOT_CLI_ORACLE === '1';
  const rest = [];

  for (let i = 0; i < rawArgs.length; i++) {
    const arg = rawArgs[i];
    if (arg === '--proxy' && rawArgs[i + 1]) {
      proxyUrl = rawArgs[++i];
    } else if (arg.startsWith('--proxy=')) {
      proxyUrl = arg.slice('--proxy='.length);
    } else if (arg === '--oracle') {
      oracle = true;
    } else {
      rest.push(arg);
    }
  }

  return {
    proxyUrl: proxyUrl.replace(/\/+$/, ''),
    oracle,
    rest,
  };
}

function warnOracle() {
  console.error('[robot-cli] ORACLE MODE: output contains hidden ground truth (berry poses, harvest quality). Never show it to a pilot.');
}

function parseFlags(args) {
  const flags = {};
  const positional = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a.startsWith('--')) {
      const eq = a.indexOf('=');
      if (eq !== -1) {
        flags[a.slice(2, eq)] = a.slice(eq + 1);
      } else {
        const key = a.slice(2);
        const next = args[i + 1];
        if (next !== undefined && !next.startsWith('--')) {
          flags[key] = next;
          i++;
        } else {
          flags[key] = true;
        }
      }
    } else {
      positional.push(a);
    }
  }
  return { flags, positional };
}

function printHelp() {
  console.log(
    [
      'Raspberry-Harvesting Robot CLI (Recording Proxy Client)',
      '',
      'Global options:',
      '  --proxy <url>    Recording Proxy URL (default: $ROBOT_PROXY_URL or http://127.0.0.1:8787)',
      '  --oracle         Include hidden ground truth in list/inspect (berry keyframes, pick/bruise/quality stats).',
      '                   Offline analysis ONLY - never for pilots (or set ROBOT_CLI_ORACLE=1). Default output is oracle-free.',
      '',
      'Commands:',
      '  spec [--json]    Print full 11-tool MCP harness specification & coordinate frame, for the sensor profile the',
      '                   proxy runs (GET /spec/profile). --profile full|realistic|realistic-registers [--extra-sensors a,b]',
      '                   prints a profile locally ($ROBOT_SENSOR_PROFILE / $ROBOT_EXTRA_SENSORS when no proxy answers)',
      '  health           Check proxy & simulator bridge health + active session status',
      '  start [flags]    Start a new timed recording session on the simulator',
      '                   --id <id> --title <t> --description <d> --weather <preset>',
      '                   --platform <quadruped|rover> --seed <int> --pilot <model> --prompt <text>',
      '                   --plantation <sparse|standard|lush|jungle> --plant-config \'<json>\'',
      '                   --replicate <n> --noise-seed <n> (sensor-noise pairing of realistic-profile runs)',
      '  tool <name> [json] Execute one of the 11 zero-cheat robotic MCP tools',
      '  stop [flags]     Finish recording, flush keyframes, save trace.json & update index.json',
      '                   --summary <text> --status <completed|aborted>',
      '  list [--json]    List all recorded traces (oracle-free unless --oracle)',
      '  inspect <id>     Show detailed summary & timeline for a recorded trace [--json] (oracle-free unless --oracle)',
      '  delete <id>      Delete a trace through the proxy (its --traces-dir). Proxy errors (404/409) are final; --local deletes from public/traces only when no proxy answers',
    ].join('\n'),
  );
}

/**
 * The pilot spec of the sensor profile the proxy actually runs (GET /spec/profile), so `spec` always documents the
 * fields the proxy returns. Local generation (--profile / --extra-sensors, or $ROBOT_SENSOR_PROFILE /
 * $ROBOT_EXTRA_SENSORS) when asked explicitly or when no proxy answers; the default is the historical full spec.
 */
async function resolvePilotSpec(proxyUrl, flags) {
  const localExtras = (v) =>
    String(v || '')
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean);
  if (typeof flags.profile === 'string') {
    return buildRobotSpec({ profile: flags.profile, extraSensors: localExtras(flags['extra-sensors']) });
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4000);
  try {
    const res = await fetch(`${proxyUrl}/spec/profile`, { signal: controller.signal });
    if (res.ok) {
      const data = await res.json();
      if (data && data.ok && typeof data.text === 'string' && data.hardware && Array.isArray(data.tools)) {
        return { profile: data.sensorProfile, hardware: data.hardware, tools: data.tools, text: data.text };
      }
    }
  } catch {
    // proxy unreachable (or an older proxy without /spec/profile): fall back to local generation
  } finally {
    clearTimeout(timer);
  }
  return buildRobotSpec({
    profile: process.env.ROBOT_SENSOR_PROFILE || 'full',
    extraSensors: localExtras(process.env.ROBOT_EXTRA_SENSORS),
  });
}

async function requestProxy(proxyUrl, method, endpoint, body) {
  const url = `${proxyUrl}${endpoint}`;
  const res = await fetch(url, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { ok: res.ok, raw: text };
  }
  if (!res.ok || data?.ok === false) {
    const errMsg = data?.error || `HTTP ${res.status} from ${method} ${url}`;
    const err = new Error(errMsg);
    err.response = data;
    err.status = res.status;
    throw err;
  }
  return data;
}

/**
 * True only when the proxy could not be reached at all (connection refused / DNS / timeout: fetch threw before any
 * HTTP response). An HTTP error (404 unknown trace, 409 trace still recording, 5xx) is the proxy's answer and must be
 * reported, never "worked around" by touching the local public/traces copy (E2E-1).
 */
function isProxyUnreachable(err) {
  return err && typeof err === 'object' && err.status === undefined && !err.response;
}

function readLocalIndex() {
  if (!fs.existsSync(INDEX_PATH)) return [];
  try {
    const parsed = JSON.parse(fs.readFileSync(INDEX_PATH, 'utf8'));
    if (Array.isArray(parsed)) return parsed;
    if (Array.isArray(parsed?.traces)) return parsed.traces;
    return [];
  } catch {
    return [];
  }
}

function writeLocalIndex(entries) {
  fs.mkdirSync(TRACES_DIR, { recursive: true });
  const payload = {
    version: 1,
    updatedAt: new Date().toISOString(),
    traces: entries,
  };
  fs.writeFileSync(INDEX_PATH, JSON.stringify(payload, null, 2) + '\n', 'utf8');
}

function formatMs(ms) {
  const totalSec = Math.max(0, Number(ms || 0) / 1000);
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, '0');
  return `${String(m).padStart(2, '0')}:${s}`;
}

function parseToolArgs(toolName, rawArgs) {
  // Prefer single JSON argument string if provided first
  const { flags, positional } = parseFlags(rawArgs);
  let argsObj = {};

  if (positional.length > 0) {
    const jsonStr = positional.join(' ').trim();
    try {
      const parsed = JSON.parse(jsonStr);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        argsObj = parsed;
      } else {
        throw new Error('Tool arguments JSON must be an object');
      }
    } catch (err) {
      throw new Error(`Invalid JSON arguments for tool "${toolName}": ${err.message}`);
    }
  }

  // Ergonomic CLI flag shorthands (e.g. `tool observe --cameras wrist,mast` or `tool record_thought --thought "..." --intent approach`)
  for (const [k, v] of Object.entries(flags)) {
    if (k === 'cameras' && typeof v === 'string') {
      argsObj.cameras = v.split(',').map((s) => s.trim()).filter(Boolean);
    } else if (v === 'true') {
      argsObj[k] = true;
    } else if (v === 'false') {
      argsObj[k] = false;
    } else if (typeof v === 'string' && /^-?\d+(\.\d+)?$/.test(v) && k !== 'thought' && k !== 'intent' && k !== 'preset' && k !== 'camera') {
      argsObj[k] = Number(v);
    } else {
      argsObj[k] = v;
    }
  }

  return argsObj;
}

async function main() {
  const { proxyUrl, oracle, rest } = extractGlobalFlags(process.argv.slice(2));
  const cmd = rest[0];

  if (!cmd || cmd === 'help' || cmd === '--help' || cmd === '-h') {
    printHelp();
    process.exit(0);
  }

  switch (cmd) {
    case 'spec': {
      const { flags } = parseFlags(rest.slice(1));
      const spec = await resolvePilotSpec(proxyUrl, flags);
      if (flags.json) {
        console.log(
          JSON.stringify(
            {
              hardware: spec.hardware,
              tools: spec.tools,
            },
            null,
            2,
          ),
        );
      } else {
        console.log(spec.text);
      }
      return;
    }

    case 'health':
    case 'status': {
      const res = await requestProxy(proxyUrl, 'GET', '/health');
      console.log(JSON.stringify(res, null, 2));
      return;
    }

    case 'start': {
      const { flags } = parseFlags(rest.slice(1));
      let plantConfig;
      const rawPlantCfg = flags['plant-config'] ?? flags.plantConfig;
      if (typeof rawPlantCfg === 'string' && rawPlantCfg.trim()) {
        try {
          plantConfig = JSON.parse(rawPlantCfg);
        } catch (err) {
          throw new Error(`Invalid --plant-config JSON: ${err.message}`);
        }
      }
      const plantationPreset = flags.plantation ?? flags['plantation-preset'] ?? flags.plantationPreset;
      const payload = {
        ...(flags.id ? { id: String(flags.id) } : {}),
        title: String(flags.title || 'Untitled Raspberry Harvest Session'),
        description: String(flags.description || flags.desc || ''),
        weather: String(flags.weather || 'golden_hour'),
        platform: String(flags.platform || 'quadruped'),
        seed: flags.seed !== undefined ? Number(flags.seed) : 42,
        ...(plantationPreset ? { plantationPreset: String(plantationPreset) } : {}),
        ...(plantConfig ? { plantConfig } : {}),
        ...(flags.replicate !== undefined ? { replicate: Number(flags.replicate) } : {}),
        ...(flags['noise-seed'] !== undefined ? { noiseSeed: Number(flags['noise-seed']) } : {}),
        pilotModel: String(flags['pilot-model'] || flags.pilotModel || flags.pilot || flags.model || 'Unknown Pilot'),
        taskPrompt: String(flags.task || flags['task-prompt'] || flags.prompt || 'Visually locate and harvest ripe crimson raspberries into the rear HarvestBin.'),
      };
      const res = await requestProxy(proxyUrl, 'POST', '/session/start', payload);
      console.log(JSON.stringify(res, null, 2));
      return;
    }

    case 'tool':
    case 'call': {
      const toolName = rest[1];
      if (!toolName) {
        throw new Error(`Missing tool name. Available tools: ${Array.from(ROBOT_TOOL_MAP.keys()).join(', ')}`);
      }
      if (!ROBOT_TOOL_MAP.has(toolName)) {
        throw new Error(
          `Unknown tool "${toolName}". Available tools: ${Array.from(ROBOT_TOOL_MAP.keys()).join(', ')}`,
        );
      }
      const argsObj = parseToolArgs(toolName, rest.slice(2));
      const res = await requestProxy(proxyUrl, 'POST', `/tool/${encodeURIComponent(toolName)}`, argsObj);
      console.log(JSON.stringify(res, null, 2));
      return;
    }

    case 'stop': {
      const { flags } = parseFlags(rest.slice(1));
      const payload = {
        ...(flags.summary ? { summary: String(flags.summary) } : {}),
        ...(flags.status ? { status: String(flags.status) } : {}),
      };
      const res = await requestProxy(proxyUrl, 'POST', '/session/stop', payload);
      console.log(JSON.stringify(res, null, 2));
      return;
    }

    case 'list': {
      const { flags } = parseFlags(rest.slice(1));
      let traces;
      try {
        const res = await requestProxy(proxyUrl, 'GET', oracle ? '/traces?oracle=1' : '/traces');
        traces = Array.isArray(res.traces) ? res.traces : [];
      } catch (proxyErr) {
        // Read-only fallback, only when no proxy answers: the project's own public/traces index
        if (!isProxyUnreachable(proxyErr)) throw proxyErr;
        console.error(`[robot-cli] proxy ${proxyUrl} unreachable: listing the local ${TRACES_DIR} instead`);
        traces = readLocalIndex();
      }
      if (oracle) {
        warnOracle();
      } else {
        traces = traces.map((t) => redactTraceForPilot(t));
      }
      if (flags.json) {
        console.log(JSON.stringify({ ok: true, count: traces.length, traces }, null, 2));
        return;
      }
      if (traces.length === 0) {
        console.log('No recorded traces found.');
        return;
      }
      console.log(`Recorded Traces (${traces.length}):`);
      for (const t of traces) {
        const stats = t.finalHarvestStats || {};
        const binned = stats.binnedCount ?? t.binnedCount ?? 0;
        const qual = stats.averageQuality ?? t.averageQuality;
        console.log(
          `  - ${t.id} | ${t.title} | ${t.pilotModel || 'pilot'} | ` +
            `${t.weatherPreset || t.weather || '?'} · ${t.platformMode || t.platform || '?'} · seed=${t.plantSeed ?? '?'} | ` +
            `binned=${binned}${oracle && qual !== undefined ? ` qual=${Math.round(qual)}%` : ''} | wall=${formatMs(t.totalWallDurationMs)} | calls=${t.toolCallCount ?? 0}`,
        );
      }
      return;
    }

    case 'inspect': {
      const { flags, positional } = parseFlags(rest.slice(1));
      const traceId = positional[0];
      if (!traceId) {
        throw new Error('Usage: node proxy/robot-cli.mjs inspect <traceId> [--json]');
      }
      let trace;
      try {
        const res = await requestProxy(
          proxyUrl,
          'GET',
          `/traces/${encodeURIComponent(traceId)}${oracle ? '?oracle=1' : ''}`,
        );
        trace = res.trace || res;
      } catch (proxyErr) {
        // Read-only fallback, only when no proxy answers (a 404 from a scratch-dir proxy is a real "not found")
        if (!isProxyUnreachable(proxyErr)) throw proxyErr;
        console.error(`[robot-cli] proxy ${proxyUrl} unreachable: reading the local ${TRACES_DIR} copy instead`);
        const localFile = path.join(TRACES_DIR, traceId, 'trace.json');
        if (!fs.existsSync(localFile)) {
          throw new Error(`Trace "${traceId}" not found via proxy or at ${localFile}`);
        }
        trace = JSON.parse(fs.readFileSync(localFile, 'utf8'));
      }
      // Keyframes hold every berry's ground-truth pose: strip them unless explicitly asked for
      if (oracle) {
        warnOracle();
      } else {
        trace = redactTraceForPilot(trace);
      }
      if (flags.json) {
        console.log(JSON.stringify(trace, null, 2));
        return;
      }
      const m = trace.meta || {};
      const h = m.finalHarvestStats || {};
      console.log(`Trace: ${m.id} — ${m.title}`);
      console.log(`  Pilot:    ${m.pilotModel} (${m.status})`);
      console.log(`  Scenario: weather=${m.weatherPreset}, platform=${m.platformMode}, seed=${m.plantSeed}`);
      console.log(
        `  Timing:   wall=${formatMs(m.totalWallDurationMs)} (think=${formatMs(m.totalThinkMs)}, action=${formatMs(m.totalActionMs)}, sim=${Number(m.totalSimDurationSec || 0).toFixed(2)}s)`,
      );
      console.log(
        oracle
          ? `  Harvest:  binned=${h.binnedCount ?? 0}, picked=${h.pickedCount ?? 0}, bruised=${h.bruisedCount ?? 0}, dropped=${h.droppedCount ?? 0}, avgQuality=${Math.round(h.averageQuality ?? 100)}%`
          : `  Harvest:  binned=${h.binnedCount ?? 0} (pick/bruise/quality stats hidden; --oracle for offline analysis)`,
      );
      console.log(`  Counts:   events=${(trace.events || []).length}, keyframes=${(trace.keyframes || []).length}`);
      if (Array.isArray(trace.events) && trace.events.length > 0) {
        console.log('  Timeline:');
        for (const ev of trace.events) {
          const imgs = ev.images ? Object.keys(ev.images).join(',') : '';
          const note = ev.thought ? ` "${ev.thought.slice(0, 72)}"` : '';
          console.log(
            `    #${String(ev.seq).padStart(2, '0')} [${formatMs(ev.tStartMs)}] ${ev.tool} ` +
              `(think=${ev.thinkGapMs}ms act=${ev.durationMs}ms ok=${ev.ok}${imgs ? ` imgs=${imgs}` : ''})${note}`,
          );
        }
      }
      return;
    }

    case 'delete': {
      const { flags, positional } = parseFlags(rest.slice(1));
      const traceId = positional[0];
      if (!traceId) {
        throw new Error('Usage: node proxy/robot-cli.mjs delete <traceId> [--local]');
      }
      if (!/^[a-zA-Z0-9._-]+$/.test(traceId) || traceId.includes('..')) {
        throw new Error(`Invalid traceId: ${traceId}`);
      }
      try {
        const res = await requestProxy(proxyUrl, 'DELETE', `/traces/${encodeURIComponent(traceId)}`);
        console.log(JSON.stringify(res, null, 2));
      } catch (proxyErr) {
        // The proxy's own answer (404 unknown id, 409 session still recording, ...) is final: never delete the
        // project's public/traces copy instead (E2E-1). A local delete happens only when no proxy answers AND it
        // was asked for explicitly with --local.
        if (!isProxyUnreachable(proxyErr)) throw proxyErr;
        if (flags.local !== true) {
          throw new Error(
            `proxy ${proxyUrl} unreachable (${proxyErr.message}); nothing deleted. Pass --local to delete ` +
              `${path.join(TRACES_DIR, traceId)} from the project's public/traces directly.`,
          );
        }
        const dir = path.join(TRACES_DIR, traceId);
        const existed = fs.existsSync(dir);
        const entries = readLocalIndex();
        const filtered = entries.filter((e) => e.id !== traceId);
        if (!existed && filtered.length === entries.length) {
          throw new Error(`Trace "${traceId}" not found in ${TRACES_DIR}; nothing deleted`);
        }
        if (existed) {
          fs.rmSync(dir, { recursive: true, force: true });
        }
        // Rewrite the index only when an entry was actually removed
        if (filtered.length !== entries.length) writeLocalIndex(filtered);
        console.log(JSON.stringify({ ok: true, deleted: traceId, mode: 'local' }, null, 2));
      }
      return;
    }

    default:
      throw new Error(`Unknown command "${cmd}". Run "node proxy/robot-cli.mjs --help" for usage.`);
  }
}

main().catch((err) => {
  const payload = {
    ok: false,
    error: err instanceof Error ? err.message : String(err),
    ...(err?.response ? { details: err.response } : {}),
  };
  console.error(JSON.stringify(payload, null, 2));
  process.exit(1);
});
