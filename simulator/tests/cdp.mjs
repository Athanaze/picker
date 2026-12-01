// Zero-dependency Chrome DevTools Protocol (CDP) client for Node 24+
// Uses native WebSocket + fetch against /usr/bin/chromium with auto-selected
// hardware GPU WebGL2 (NVIDIA Vulkan -> EGL -> SwiftShader fallback).

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export class CDPClient {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) {
          reject(new Error(`CDP ${msg.error.code}: ${msg.error.message}`));
        } else {
          resolve(msg.result);
        }
      } else if (msg.method) {
        const set = this.listeners.get(msg.method);
        if (set) {
          for (const fn of set) fn(msg.params);
        }
      }
    };
  }

  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, new Set());
    this.listeners.get(method).add(fn);
    return () => this.listeners.get(method)?.delete(fn);
  }

  close() {
    try {
      this.ws.close();
    } catch {}
  }
}

async function waitForEndpoint(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return await res.json();
    } catch {}
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

function resolveGpuLaunchConfig() {
  const nvidiaIcdPath = '/usr/share/vulkan/icd.d/nvidia_icd.json';
  const req = String(process.env.HEADLESS_GPU || '').trim().toLowerCase();

  if (req === 'nvidia' || (!req && fs.existsSync(nvidiaIcdPath))) {
    return {
      backend: 'nvidia',
      flags: ['--use-gl=angle', '--use-angle=vulkan', '--enable-features=Vulkan'],
      env: {
        __NV_PRIME_RENDER_OFFLOAD: '1',
        __GLX_VENDOR_LIBRARY_NAME: 'nvidia',
        VK_DRIVER_FILES: nvidiaIcdPath,
      },
    };
  }

  if (req === 'egl' || (!req && fs.existsSync('/dev/dri/renderD128'))) {
    return {
      backend: 'egl',
      flags: ['--use-gl=angle', '--use-angle=gl-egl', '--ozone-platform=headless'],
      env: {},
    };
  }

  return {
    backend: 'swiftshader',
    flags: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
    env: {},
  };
}

export async function launchHeadlessBrowser({
  width = 1440,
  height = 900,
  port = 9222 + Math.floor(Math.random() * 500),
  executablePath = '/usr/bin/chromium',
} = {}) {
  const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), 'chromium-verify-'));
  const gpu = resolveGpuLaunchConfig();
  const args = [
    '--headless=new',
    '--no-sandbox',
    '--disable-gpu-sandbox',
    '--disable-crash-reporter',
    '--disable-breakpad',
    '--disable-dev-shm-usage',
    '--disable-background-timer-throttling',
    '--disable-renderer-backgrounding',
    '--disable-backgrounding-occluded-windows',
    '--autoplay-policy=no-user-gesture-required',
    `--user-data-dir=${profileDir}`,
    `--remote-debugging-port=${port}`,
    '--enable-webgl',
    ...gpu.flags,
    '--ignore-gpu-blocklist',
    `--window-size=${width},${height}`,
    'about:blank',
  ];

  const proc = spawn(executablePath, args, {
    env: {
      ...process.env,
      ...gpu.env,
      HOME: profileDir,
      XDG_CONFIG_HOME: profileDir,
      XDG_CACHE_HOME: profileDir,
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  const stderrLines = [];
  proc.stderr.on('data', (chunk) => {
    stderrLines.push(chunk.toString());
  });

  const targets = await waitForEndpoint(`http://127.0.0.1:${port}/json/list`, 15000);
  const pageTarget = targets.find((t) => t.type === 'page') || targets[0];
  if (!pageTarget?.webSocketDebuggerUrl) {
    proc.kill('SIGKILL');
    throw new Error(`No CDP page target found. stderr:\n${stderrLines.join('')}`);
  }

  const ws = new WebSocket(pageTarget.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = (e) => reject(new Error(`CDP WebSocket error: ${e.message || e}`));
  });

  const cdp = new CDPClient(ws);
  await cdp.send('Page.enable');
  await cdp.send('Runtime.enable');
  await cdp.send('Log.enable');
  await cdp.send('Network.enable');
  await cdp.send('Emulation.setDeviceMetricsOverride', {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: false,
  });

  const consoleMessages = [];
  const pageErrors = [];
  const networkFailures = [];
  const webglErrors = [];

  const checkWebGL = (text) => {
    if (
      /WEBGL|WebGL|THREE\.WebGLProgram|Shader Error|FRAGMENT|VERTEX|gl\.|GL_INVALID|INVALID_OPERATION|compileShader|linkProgram/i.test(
        text
      )
    ) {
      webglErrors.push(text);
    }
  };

  cdp.on('Runtime.consoleAPICalled', (params) => {
    const text = (params.args || [])
      .map((a) => (a.value !== undefined ? String(a.value) : a.description || a.type))
      .join(' ');
    consoleMessages.push({ type: params.type, text, ts: Date.now() });
    if (params.type === 'error' || params.type === 'warning') {
      checkWebGL(text);
    }
  });

  cdp.on('Runtime.exceptionThrown', (params) => {
    const details = params.exceptionDetails || {};
    const text =
      details.exception?.description ||
      details.text ||
      JSON.stringify(details);
    pageErrors.push({
      text,
      url: details.url,
      lineNumber: details.lineNumber,
      columnNumber: details.columnNumber,
    });
    checkWebGL(text);
  });

  cdp.on('Log.entryAdded', (params) => {
    const entry = params.entry || {};
    if (entry.level === 'error' || entry.level === 'warning') {
      const text = `[${entry.source}] ${entry.text}`;
      consoleMessages.push({ type: entry.level, text, ts: Date.now() });
      checkWebGL(text);
    }
  });

  cdp.on('Network.loadingFailed', (params) => {
    if (!params.canceled) {
      networkFailures.push({
        requestId: params.requestId,
        type: params.type,
        errorText: params.errorText,
      });
    }
  });

  const evaluate = async (expression, { awaitPromise = true } = {}) => {
    const res = await cdp.send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise,
    });
    if (res.exceptionDetails) {
      const errText =
        res.exceptionDetails.exception?.description ||
        res.exceptionDetails.text ||
        'Evaluation error';
      throw new Error(`Page eval failed: ${errText}`);
    }
    return res.result?.value;
  };

  const navigate = async (url, waitMs = 1500) => {
    const loadPromise = new Promise((resolve) => {
      const off = cdp.on('Page.loadEventFired', () => {
        off();
        resolve();
      });
    });
    await cdp.send('Page.navigate', { url });
    await Promise.race([loadPromise, new Promise((r) => setTimeout(r, 20000))]);
    if (waitMs > 0) await new Promise((r) => setTimeout(r, waitMs));
  };

  const waitForCondition = async (expr, timeoutMs = 20000, pollMs = 200) => {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      const val = await evaluate(expr).catch(() => false);
      if (val) return val;
      await new Promise((r) => setTimeout(r, pollMs));
    }
    throw new Error(`Timed out waiting for condition: ${expr}`);
  };

  const screenshot = async (outPath) => {
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    const { data } = await cdp.send('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(outPath, Buffer.from(data, 'base64'));
    return outPath;
  };

  const mouseDrag = async (x0, y0, x1, y1, steps = 12) => {
    await cdp.send('Input.dispatchMouseEvent', {
      type: 'mousePressed',
      x: x0,
      y: y0,
      button: 'left',
      clickCount: 1,
    });
    for (let i = 1; i <= steps; i++) {
      const t = i / steps;
      await cdp.send('Input.dispatchMouseEvent', {
        type: 'mouseMoved',
        x: x0 + (x1 - x0) * t,
        y: y0 + (y1 - y0) * t,
        button: 'left',
      });
      await new Promise((r) => setTimeout(r, 20));
    }
    await cdp.send('Input.dispatchMouseEvent', {
      type: 'mouseReleased',
      x: x1,
      y: y1,
      button: 'left',
      clickCount: 1,
    });
  };

  const mouseWheel = async (x, y, deltaY) => {
    await cdp.send('Input.dispatchMouseEvent', {
      type: 'mouseWheel',
      x,
      y,
      deltaX: 0,
      deltaY,
    });
  };

  const close = async () => {
    cdp.close();
    try {
      proc.kill('SIGTERM');
    } catch {}
    await new Promise((r) => setTimeout(r, 300));
    try {
      proc.kill('SIGKILL');
    } catch {}
    try {
      fs.rmSync(profileDir, { recursive: true, force: true });
    } catch {}
  };

  return {
    cdp,
    gpuBackend: gpu.backend,
    evaluate,
    navigate,
    waitForCondition,
    screenshot,
    mouseDrag,
    mouseWheel,
    consoleMessages,
    pageErrors,
    networkFailures,
    webglErrors,
    close,
  };
}
