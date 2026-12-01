#!/usr/bin/env node
// Headless Simulator Runner:
// Boots a dedicated Vite dev server on --sim-port <port> and launches a headless Chromium WebGL2
// browser pointed at http://127.0.0.1:<sim-port>, waiting until physicsReady && arm.cadLoaded
// and the Vite SSE bridge reports a connected simulator client.
// Supports running multiple independent instances simultaneously on different ports.

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { launchHeadlessBrowser } from '../tests/cdp.mjs';

const PROJECT_ROOT = path.resolve(import.meta.dirname, '..');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function parseCliArgs(argv) {
  const opts = {
    simPort: Number(process.env.SIM_PORT || 5180),
    cdpPort: process.env.CDP_PORT ? Number(process.env.CDP_PORT) : null,
    width: Number(process.env.SIM_WIDTH || 640),
    height: Number(process.env.SIM_HEIGHT || 400),
    timeoutMs: Number(process.env.SIM_BOOT_TIMEOUT_MS || 60000),
    disablePostFx: process.env.SIM_KEEP_POSTFX !== '1',
    // Frame pacing of the sim page (src/core/FramePacer.ts): 'pilot' = fixed 60 Hz physics, main viewport rendered at
    // 2 Hz (pilots only see the optical cameras, which render fresh on demand), UI at 2 Hz. 'interactive' = old cadence.
    pacing: process.env.SIM_PACING === 'interactive' ? 'interactive' : 'pilot',
    mainViewHz: process.env.SIM_MAIN_VIEW_HZ ? Number(process.env.SIM_MAIN_VIEW_HZ) : null,
    showHud: process.env.SIM_SHOW_HUD === '1',
    // Frozen Vite (proxy/vite-frozen.mjs: HMR + file watcher off) so a src/ edit cannot hot-reload and reset a
    // recording pilot page. --live-reload / SIM_LIVE_RELOAD=1 restores the plain Vite CLI (dev convenience only).
    liveReload: process.env.SIM_LIVE_RELOAD === '1',
    verbose: false,
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--sim-port' || arg === '--port') {
      opts.simPort = Number(argv[++i]);
    } else if (arg.startsWith('--sim-port=')) {
      opts.simPort = Number(arg.slice('--sim-port='.length));
    } else if (arg === '--cdp-port') {
      opts.cdpPort = Number(argv[++i]);
    } else if (arg.startsWith('--cdp-port=')) {
      opts.cdpPort = Number(arg.slice('--cdp-port='.length));
    } else if (arg === '--width') {
      opts.width = Number(argv[++i]);
    } else if (arg === '--height') {
      opts.height = Number(argv[++i]);
    } else if (arg === '--timeout') {
      opts.timeoutMs = Number(argv[++i]);
    } else if (arg === '--keep-postfx') {
      opts.disablePostFx = false;
    } else if (arg === '--pacing') {
      opts.pacing = argv[++i] === 'interactive' ? 'interactive' : 'pilot';
    } else if (arg.startsWith('--pacing=')) {
      opts.pacing = arg.slice('--pacing='.length) === 'interactive' ? 'interactive' : 'pilot';
    } else if (arg === '--show-hud') {
      opts.showHud = true;
    } else if (arg === '--live-reload') {
      opts.liveReload = true;
    } else if (arg === '--main-view-hz') {
      opts.mainViewHz = Number(argv[++i]);
    } else if (arg.startsWith('--main-view-hz=')) {
      opts.mainViewHz = Number(arg.slice('--main-view-hz='.length));
    } else if (arg === '--verbose' || arg === '-v') {
      opts.verbose = true;
    } else if (arg === '--help' || arg === '-h') {
      console.log(
        [
          'Usage: node proxy/sim-runner.mjs [options]',
          '',
          'Options:',
          '  --sim-port <port>   Vite dev server port (default: 5180 or $SIM_PORT)',
          '  --cdp-port <port>   Chromium CDP port (default: deterministic from sim-port)',
          '  --width <px>        Headless viewport width (default: 640)',
          '  --height <px>       Headless viewport height (default: 400)',
          '  --keep-postfx       Keep main-viewport PostFX enabled (disabled by default for ~5x faster headless piloting)',
          '  --pacing <mode>     pilot (default): fixed 60 Hz physics, main viewport rendered at 2 Hz, UI at 2 Hz (low CPU;',
          '                      optical cameras still render fresh on every capture). interactive: main viewport at up to 60 fps',
          '  --main-view-hz <n>  Main-viewport render cap in Hz for --pacing pilot (default 2, max 60)',
          '  --show-hud          Keep the HUD overlay visible under --pacing pilot (hidden by default: nobody watches it)',
          '  --live-reload       Serve with the plain Vite CLI (HMR + file watcher ON). Default is a frozen server',
          '                      (proxy/vite-frozen.mjs) so editing src/ never reloads / resets a recording pilot page',
          '  --timeout <ms>      Startup timeout in ms (default: 60000)',
          '  --verbose           Forward Vite and browser console logs',
        ].join('\n'),
      );
      process.exit(0);
    }
  }

  if (!Number.isInteger(opts.simPort) || opts.simPort < 1024 || opts.simPort > 65535) {
    throw new Error(`Invalid --sim-port: ${opts.simPort}`);
  }
  if (opts.mainViewHz !== null && !(opts.mainViewHz > 0)) {
    throw new Error(`Invalid --main-view-hz: ${opts.mainViewHz}`);
  }
  if (opts.cdpPort === null) {
    // Deterministic non-colliding CDP debug port derived from simPort (e.g. 5180 -> 9580)
    opts.cdpPort = 9200 + (opts.simPort % 800);
  }
  return opts;
}

async function waitForHealth(simUrl, timeoutMs, viteProc, viteLogs) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (viteProc.exitCode !== null) {
      throw new Error(
        `Vite server exited prematurely (code=${viteProc.exitCode}):\n${viteLogs.slice(-20).join('')}`,
      );
    }
    try {
      const res = await fetch(`${simUrl}/api/sim/health`);
      if (res.ok) {
        return await res.json();
      }
    } catch {
      // Server still booting
    }
    await sleep(250);
  }
  throw new Error(`Timed out waiting for Vite server at ${simUrl}`);
}

async function waitForBridgeClient(simUrl, timeoutMs) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${simUrl}/api/sim/health`);
      if (res.ok) {
        const body = await res.json();
        if (body.connectedClients >= 1) {
          return body;
        }
      }
    } catch {
      // Retry
    }
    await sleep(250);
  }
  throw new Error(`Timed out waiting for simulator SSE bridge connection at ${simUrl}`);
}

function spawnVite(simPort, verbose, liveReload = false) {
  const localVite = path.join(PROJECT_ROOT, 'node_modules', '.bin', 'vite');
  let cmd;
  let args;
  if (!liveReload) {
    // HMR + file watcher off: a src/ edit during a recording cannot reload / reset this pilot's page
    cmd = process.execPath;
    args = [path.join(PROJECT_ROOT, 'proxy', 'vite-frozen.mjs'), '--host', '127.0.0.1', '--port', String(simPort)];
  } else {
    cmd = fs.existsSync(localVite) ? localVite : 'npx';
    args = fs.existsSync(localVite)
      ? ['--host', '127.0.0.1', '--port', String(simPort), '--strictPort']
      : ['vite', '--host', '127.0.0.1', '--port', String(simPort), '--strictPort'];
  }

  const proc = spawn(cmd, args, {
    cwd: PROJECT_ROOT,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, FORCE_COLOR: '0' },
  });

  const logs = [];
  const onData = (chunk) => {
    const text = chunk.toString();
    logs.push(text);
    if (logs.length > 200) logs.shift();
    if (verbose) {
      process.stderr.write(`[vite:${simPort}] ${text}`);
    }
  };
  proc.stdout.on('data', onData);
  proc.stderr.on('data', onData);

  return { proc, logs };
}

export async function startSimRunner({
  simPort = 5180,
  cdpPort = 9200 + (simPort % 800),
  width = 640,
  height = 400,
  timeoutMs = 60000,
  disablePostFx = true,
  pacing = 'pilot',
  mainViewHz = null,
  showHud = false,
  liveReload = false,
  verbose = false,
} = {}) {
  const simUrl = `http://127.0.0.1:${simPort}`;
  const pageParams = new URLSearchParams();
  // The bridge routes every proxy command to the pilot page that registered as such, never to a viewer tab the
  // user opens on the same port (that tab would otherwise hijack the pilot's commands and recording)
  pageParams.set('bridge', 'pilot');
  if (pacing === 'pilot') pageParams.set('pacing', 'pilot');
  if (mainViewHz !== null && mainViewHz !== undefined) pageParams.set('mainViewHz', String(mainViewHz));
  if (pacing === 'pilot' && showHud) pageParams.set('hud', '1');
  const pageUrl = pageParams.size > 0 ? `${simUrl}/?${pageParams}` : simUrl;
  let vite = null;
  let browser = null;
  let closed = false;

  const stop = async () => {
    if (closed) return;
    closed = true;
    if (browser) {
      try {
        await browser.close();
      } catch {
        // Ignore cleanup errors
      }
      browser = null;
    }
    if (vite?.proc && vite.proc.exitCode === null) {
      try {
        vite.proc.kill('SIGTERM');
      } catch {
        // Ignore
      }
      const deadline = Date.now() + 2500;
      while (vite.proc.exitCode === null && Date.now() < deadline) {
        await sleep(100);
      }
      if (vite.proc.exitCode === null) {
        try {
          vite.proc.kill('SIGKILL');
        } catch {
          // Ignore
        }
      }
    }
  };

  try {
    console.error(`[sim-runner] Starting Vite dev server on ${simUrl}...`);
    vite = spawnVite(simPort, verbose, liveReload);
    await waitForHealth(simUrl, Math.min(25000, timeoutMs), vite.proc, vite.logs);

    console.error(`[sim-runner] Launching headless Chromium WebGL2 (cdpPort=${cdpPort}, ${width}x${height})...`);
    browser = await launchHeadlessBrowser({
      width,
      height,
      port: cdpPort,
    });

    browser.cdp.on('Runtime.exceptionThrown', (params) => {
      const msg = params?.exceptionDetails?.exception?.description || params?.exceptionDetails?.text || 'Page exception';
      console.error(`[sim-runner:${simPort}] Browser exception: ${msg}`);
    });

    if (verbose) {
      browser.cdp.on('Runtime.consoleAPICalled', (params) => {
        if (params.type === 'error' || params.type === 'warning') {
          const text = (params.args || []).map((a) => a.value ?? a.description ?? a.type).join(' ');
          console.error(`[browser:${simPort} ${params.type}] ${text}`);
        }
      });
    }

    await browser.navigate(pageUrl, 1200);

    console.error(`[sim-runner] Waiting for physicsReady && arm.cadLoaded on ${simUrl}...`);
    await browser.waitForCondition(
      `(() => {
        const sim = window.__SIM__;
        if (!sim || typeof sim.getState !== 'function') return false;
        const st = sim.getState();
        return Boolean(st && st.physicsReady && st.arm && st.arm.cadLoaded);
      })()`,
      timeoutMs,
      300,
    );

    // Disable main-viewport PostFX in invisible headless browser (~80% faster SwiftShader stepping;
    // robot optical cameras render independently via OpticalCameraRig + OpticalShaders at full 512x384!)
    if (disablePostFx) {
      await browser.evaluate(`(() => {
        if (window.__SIM__ && typeof window.__SIM__.setPostFX === 'function') {
          window.__SIM__.setPostFX({ enabled: false });
        }
      })()`);
    }

    await waitForBridgeClient(simUrl, 15000);

    // Let one short settle beat pass so initial optical camera frames & PMREM settle cleanly
    await sleep(400);

    const status = await browser.evaluate(`(() => {
      const st = window.__SIM__.getState();
      let webglRenderer = 'unknown';
      try {
        const gl =
          window.__SIM__?.renderer?.getContext?.() ||
          document.createElement('canvas').getContext('webgl2');
        if (gl) {
          const ext = gl.getExtension('WEBGL_debug_renderer_info');
          webglRenderer = ext
            ? String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) || gl.getParameter(gl.RENDERER))
            : String(gl.getParameter(gl.RENDERER));
        }
      } catch {}
      return {
        physicsReady: st.physicsReady,
        cadLoaded: st.arm?.cadLoaded,
        fps: st.fps,
        platform: st.base?.mode,
        weather: st.weather?.preset,
        seed: st.plantConfig?.seed,
        postFxEnabled: Boolean(st.postFx?.enabled),
        pacing: typeof window.__SIM__.getFramePacerStats === 'function' ? window.__SIM__.getFramePacerStats() : null,
        webglRenderer,
      };
    })()`);

    return {
      simPort,
      cdpPort,
      simUrl,
      pageUrl,
      width,
      height,
      gpuBackend: browser.gpuBackend || 'unknown',
      status,
      viteProc: vite.proc,
      browser,
      stop,
    };
  } catch (err) {
    await stop();
    throw err;
  }
}

async function main() {
  const opts = parseCliArgs(process.argv.slice(2));
  const runner = await startSimRunner(opts);

  console.log(
    `[sim-runner] READY simPort=${runner.simPort} url=${runner.simUrl} cdpPort=${runner.cdpPort} ` +
      `viewport=${runner.width}x${runner.height} postFx=${runner.status.postFxEnabled ? 'on' : 'off'} ` +
      `gpu=${runner.gpuBackend} fps=${runner.status.fps} ` +
      (runner.status.pacing
        ? `pacing=${runner.status.pacing.profile} physicsHz=${runner.status.pacing.physicsHz} ` +
          `mainViewHz=${runner.status.pacing.mainViewHz} uiHz=${runner.status.pacing.uiHz} `
        : '') +
      `renderer="${runner.status.webglRenderer}" ` +
      `vite=${opts.liveReload ? 'live-reload' : 'frozen'} ` +
      `platform=${runner.status.platform} weather=${runner.status.weather} seed=${runner.status.seed}`,
  );

  let shuttingDown = false;
  const shutdown = async (signal, code = 0) => {
    if (shuttingDown) return;
    shuttingDown = true;
    console.error(`[sim-runner] Shutting down (${signal}) simPort=${runner.simPort}...`);
    await runner.stop();
    process.exit(code);
  };

  process.on('SIGINT', () => void shutdown('SIGINT', 0));
  process.on('SIGTERM', () => void shutdown('SIGTERM', 0));

  runner.viteProc.on('exit', (code, signal) => {
    if (!shuttingDown) {
      console.error(`[sim-runner] Vite exited unexpectedly (code=${code}, signal=${signal})`);
      void shutdown('vite-exit', 1);
    }
  });

  runner.browser.cdp.ws.addEventListener('close', () => {
    if (!shuttingDown) {
      console.error(`[sim-runner] Headless Chromium CDP connection closed unexpectedly`);
      void shutdown('browser-exit', 1);
    }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch((err) => {
    console.error(`[sim-runner] FATAL: ${err instanceof Error ? err.stack || err.message : String(err)}`);
    process.exit(1);
  });
}
