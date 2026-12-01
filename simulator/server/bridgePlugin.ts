import type { Plugin } from 'vite';
import type { IncomingMessage, ServerResponse } from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

interface PendingCommand {
  id: string;
  resolve: (value: unknown) => void;
  reject: (err: Error) => void;
  timer: ReturnType<typeof setTimeout>;
}

const MIME_BY_EXT: Record<string, string> = {
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
};

/**
 * Vite dev-server middleware exposing HTTP + SSE bridge endpoints for external
 * Python/Node/MCP LLM harnesses, Recording Proxy Gateways & automated tests:
 *   GET  /api/sim/health         -> bridge status & connected simulator clients
 *   GET  /api/sim/state          -> full SimSnapshot JSON (audit / diagnostics)
 *   GET  /api/sim/proprioception -> STRICT ZERO-CHEAT hardware sensor telemetry ONLY
 *   GET  /api/sim/cameras        -> live optical camera frames (?ids=wrist,mast,front&includeDepth=1[&depthMinVfovDeg=30])
 *   GET  /api/sim/keyframes      -> drains newly recorded 3D TraceKeyframes from TraceRecorder
 *   POST /api/sim/command        -> executes SimCommand JSON ({ type, payload })
 *   GET  /traces/*               -> serves live-created files from public/traces/* with no-store cache (then from the
 *                                   read-only roots in SIM_EXTRA_TRACES_DIRS, e.g. a proxy --traces-dir folder)
 *
 * Browser SimEngine connects to:
 *   GET  /api/sim/internal/events         (SSE stream receiving commands)
 *   POST /api/sim/internal/state          (pushes periodic state snapshot)
 *   POST /api/sim/internal/command-result (returns command response)
 */
export function simBridgePlugin(): Plugin {
  let latestState: unknown = null;
  let lastStateAt = 0;
  let cmdCounter = 0;
  let rootDir = process.cwd();
  const sseClients = new Set<ServerResponse>();
  /**
   * SSE clients that registered as the headless PILOT page (`?role=pilot`, set by proxy/sim-runner.mjs via the page
   * URL `bridge=pilot`), in connection order. When one is connected, every bridge command goes to it, never to a
   * viewer tab someone opens on the same port (that tab used to receive all tool calls, keyframe drains and captures).
   */
  const pilotClients = new Set<ServerResponse>();
  const pendingCommands = new Map<string, PendingCommand>();

  function setCors(res: ServerResponse): void {
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
    res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  }

  function sendJson(res: ServerResponse, status: number, body: unknown): void {
    setCors(res);
    res.statusCode = status;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.end(JSON.stringify(body));
  }

  async function readJsonBody(req: IncomingMessage): Promise<unknown> {
    return new Promise((resolve, reject) => {
      const chunks: Buffer[] = [];
      let total = 0;
      const MAX_BYTES = 24 * 1024 * 1024; // 24 MB (allows multi-cam RGB+Depth + keyframe batches)
      req.on('data', (chunk: Buffer) => {
        total += chunk.length;
        if (total > MAX_BYTES) {
          reject(new Error('Request payload too large'));
          req.destroy();
          return;
        }
        chunks.push(chunk);
      });
      req.on('end', () => {
        if (chunks.length === 0) {
          resolve({});
          return;
        }
        try {
          resolve(JSON.parse(Buffer.concat(chunks).toString('utf8')));
        } catch (err) {
          reject(err instanceof Error ? err : new Error('Invalid JSON'));
        }
      });
      req.on('error', reject);
    });
  }

  function dispatchToBrowser(command: unknown, timeoutMs = 20000): Promise<unknown> {
    if (sseClients.size === 0) {
      return Promise.reject(
        new Error('No simulator browser client connected to /api/sim/internal/events'),
      );
    }
    const id = `cmd_${Date.now()}_${++cmdCounter}`;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pendingCommands.delete(id);
        reject(new Error(`Simulator command ${id} timed out after ${timeoutMs}ms`));
      }, timeoutMs);

      pendingCommands.set(id, { id, resolve, reject, timer });

      const payload = `data: ${JSON.stringify({ id, command })}\n\n`;
      // Registered pilot page first (oldest still-connected one: a reload re-registers), else the newest client
      let target: ServerResponse | undefined;
      for (const c of pilotClients) {
        if (sseClients.has(c)) {
          target = c;
          break;
        }
      }
      if (!target) {
        const clients = Array.from(sseClients);
        target = clients[clients.length - 1];
      }
      try {
        target.write(payload);
      } catch (err) {
        clearTimeout(timer);
        pendingCommands.delete(id);
        sseClients.delete(target);
        pilotClients.delete(target);
        reject(err instanceof Error ? err : new Error('Failed to write SSE command'));
      }
    });
  }

  return {
    name: 'raspberry-sim-bridge',
    configResolved(config) {
      rootDir = config.root;
    },
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const rawUrl = req.url ?? '';

        // Serve live-written public/traces/* files immediately with Cache-Control: no-store
        if (rawUrl.startsWith('/traces/') && (req.method === 'GET' || req.method === 'HEAD')) {
          const url = new URL(rawUrl, 'http://127.0.0.1');
          const relPath = decodeURIComponent(url.pathname).replace(/^\/traces\//, '');
          const tracesRoot = path.resolve(rootDir, 'public', 'traces');
          let fullPath = path.resolve(tracesRoot, relPath);
          let inRoot = fullPath.startsWith(tracesRoot + path.sep);
          // Extra read-only trace roots (SIM_EXTRA_TRACES_DIRS, path-delimited; e.g. a proxy --traces-dir scratch
          // folder): a trace loaded from there finds its captured camera images too (E2E-9). index.json stays
          // public/traces' own.
          if (!(inRoot && fs.existsSync(fullPath)) && relPath !== 'index.json') {
            for (const extra of (process.env.SIM_EXTRA_TRACES_DIRS ?? '').split(path.delimiter).filter(Boolean)) {
              const root = path.resolve(extra);
              const cand = path.resolve(root, relPath);
              if (cand.startsWith(root + path.sep) && fs.existsSync(cand)) {
                fullPath = cand;
                inRoot = true;
                break;
              }
            }
          }
          if (inRoot && fs.existsSync(fullPath) && fs.statSync(fullPath).isFile()) {
            const ext = path.extname(fullPath).toLowerCase();
            setCors(res);
            res.statusCode = 200;
            res.setHeader('Content-Type', MIME_BY_EXT[ext] ?? 'application/octet-stream');
            res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
            if (req.method === 'HEAD') {
              res.end();
              return;
            }
            fs.createReadStream(fullPath).pipe(res);
            return;
          }
          // Return clean empty index if index.json hasn't been created yet
          if (relPath === 'index.json') {
            sendJson(res, 200, { version: 1, updatedAt: new Date().toISOString(), traces: [] });
            return;
          }
          next();
          return;
        }

        if (!rawUrl.startsWith('/api/sim')) {
          next();
          return;
        }

        const url = new URL(rawUrl, 'http://127.0.0.1');
        const pathname = url.pathname;

        if (req.method === 'OPTIONS') {
          setCors(res);
          res.statusCode = 204;
          res.end();
          return;
        }

        // ---- Internal Browser <-> Bridge SSE channel ----
        if (pathname === '/api/sim/internal/events' && req.method === 'GET') {
          setCors(res);
          res.writeHead(200, {
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache, no-transform',
            Connection: 'keep-alive',
          });
          res.write(': connected\n\n');
          sseClients.add(res);
          if (url.searchParams.get('role') === 'pilot') pilotClients.add(res);

          const heartbeat = setInterval(() => {
            try {
              res.write(': ping\n\n');
            } catch {
              clearInterval(heartbeat);
              sseClients.delete(res);
              pilotClients.delete(res);
            }
          }, 15000);

          req.on('close', () => {
            clearInterval(heartbeat);
            sseClients.delete(res);
            pilotClients.delete(res);
          });
          return;
        }

        if (pathname === '/api/sim/internal/state' && req.method === 'POST') {
          try {
            latestState = await readJsonBody(req);
            lastStateAt = Date.now();
            sendJson(res, 200, { ok: true });
          } catch (err) {
            sendJson(res, 400, { ok: false, error: String(err) });
          }
          return;
        }

        if (pathname === '/api/sim/internal/command-result' && req.method === 'POST') {
          try {
            const body = (await readJsonBody(req)) as {
              id?: string;
              ok?: boolean;
              result?: unknown;
              error?: string;
            };
            const pending = body.id ? pendingCommands.get(body.id) : undefined;
            if (pending) {
              clearTimeout(pending.timer);
              pendingCommands.delete(body.id!);
              if (body.ok === false) {
                pending.reject(new Error(body.error ?? 'Command execution failed'));
              } else {
                pending.resolve(body.result ?? {});
              }
            }
            sendJson(res, 200, { ok: true });
          } catch (err) {
            sendJson(res, 400, { ok: false, error: String(err) });
          }
          return;
        }

        // ---- Public External Harness & Recording Proxy API ----
        if (pathname === '/api/sim/health' && req.method === 'GET') {
          sendJson(res, 200, {
            ok: true,
            connectedClients: sseClients.size,
            pilotClients: Array.from(pilotClients).filter((c) => sseClients.has(c)).length,
            hasState: latestState !== null,
            lastStateAgeMs: lastStateAt > 0 ? Date.now() - lastStateAt : null,
          });
          return;
        }

        if (pathname === '/api/sim/state' && req.method === 'GET') {
          if (sseClients.size > 0 && Date.now() - lastStateAt > 500) {
            try {
              const fresh = await dispatchToBrowser({ type: '__get_state' }, 25000);
              latestState = fresh;
              lastStateAt = Date.now();
            } catch {
              // Fall back to cached state below
            }
          }
          if (!latestState) {
            sendJson(res, 503, {
              ok: false,
              error: 'Simulator state not yet available (open the app in a browser first)',
            });
            return;
          }
          sendJson(res, 200, latestState);
          return;
        }

        // STRICT ZERO-CHEAT SENSOR PROPRIOCEPTION ENDPOINT (NO oracle berry positions/IDs!)
        if (pathname === '/api/sim/proprioception' && req.method === 'GET') {
          try {
            const proprio = await dispatchToBrowser({ type: '__get_proprioception' }, 30000);
            sendJson(res, 200, { ok: true, proprioception: proprio });
          } catch (err) {
            sendJson(res, 503, {
              ok: false,
              error: err instanceof Error ? err.message : String(err),
            });
          }
          return;
        }

        // DRAINS NEWLY BUFFERED 3D KEYFRAMES FROM TRACERECORDER
        if (pathname === '/api/sim/keyframes' && req.method === 'GET') {
          try {
            const drained = await dispatchToBrowser({ type: '__drain_keyframes' }, 30000);
            sendJson(res, 200, { ok: true, ...(drained as Record<string, unknown>) });
          } catch (err) {
            sendJson(res, 503, {
              ok: false,
              error: err instanceof Error ? err.message : String(err),
            });
          }
          return;
        }

        if (pathname === '/api/sim/cameras' && req.method === 'GET') {
          const idsParam = url.searchParams.get('ids');
          const includeDepth =
            url.searchParams.get('includeDepth') === '1' ||
            url.searchParams.get('includeDepth') === 'true';
          const formatParam = url.searchParams.get('format');
          const format = formatParam === 'png' || formatParam === 'image/png' ? 'image/png' : 'image/jpeg';
          // Minimum vertical FOV (deg) of the depth map (a co-mounted ToF that does not zoom with the lens)
          const depthMinVfovRaw = Number(url.searchParams.get('depthMinVfovDeg'));
          const depthMinVfovDeg = Number.isFinite(depthMinVfovRaw) && depthMinVfovRaw > 0 ? depthMinVfovRaw : undefined;
          const cameras = idsParam
            ? idsParam
                .split(',')
                .map((s) => s.trim())
                .filter(Boolean)
            : ['wrist', 'mast', 'front'];
          try {
            const result = await dispatchToBrowser(
              { type: 'capture_cameras', payload: { cameras, includeDepth, format, depthMinVfovDeg } },
              65000,
            );
            sendJson(res, 200, { ok: true, ...(result as Record<string, unknown>) });
          } catch (err) {
            sendJson(res, 503, { ok: false, error: err instanceof Error ? err.message : String(err) });
          }
          return;
        }

        if (pathname === '/api/sim/command' && req.method === 'POST') {
          try {
            const cmd = await readJsonBody(req);
            const result = await dispatchToBrowser(cmd, 75000);
            sendJson(res, 200, { ok: true, result });
          } catch (err) {
            sendJson(res, 500, { ok: false, error: err instanceof Error ? err.message : String(err) });
          }
          return;
        }

        next();
      });
    },
  };
}
