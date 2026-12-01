#!/usr/bin/env node
// Frozen Vite dev server for headless pilot / QA pages.
//
// Same project config (vite.config.ts: React + the sim bridge plugin), but with HMR and the file watcher OFF:
// an edit under src/ while a pilot session is recording must not hot-reload (React Fast Refresh disposes and
// recreates SimEngine; a main.tsx edit reloads the page), which would silently reset the scene, switch the
// recorder off and leave a truncated trace. With the watcher off every module is served as it was when the page
// first loaded it, so a running page keeps one consistent build. Start a new runner to pick up code changes.
//
// Usage: node proxy/vite-frozen.mjs --port <port> [--host 127.0.0.1]
// Used by proxy/sim-runner.mjs (default; `--live-reload` restores the plain Vite CLI) and the browser test scripts.

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = path.resolve(__dirname, '..');

function parseArgs(argv) {
  const opts = { port: 5180, host: '127.0.0.1' };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--port') opts.port = Number(argv[++i]);
    else if (a.startsWith('--port=')) opts.port = Number(a.slice('--port='.length));
    else if (a === '--host') opts.host = String(argv[++i]);
    else if (a.startsWith('--host=')) opts.host = a.slice('--host='.length);
  }
  if (!Number.isInteger(opts.port) || opts.port <= 0 || opts.port > 65535) {
    throw new Error(`Invalid --port: ${opts.port}`);
  }
  return opts;
}

const opts = parseArgs(process.argv.slice(2));
const server = await createServer({
  root: PROJECT_ROOT,
  configFile: path.join(PROJECT_ROOT, 'vite.config.ts'),
  clearScreen: false,
  server: {
    host: opts.host,
    port: opts.port,
    strictPort: true,
    hmr: false,
    watch: null,
  },
});
await server.listen();
console.log(`[vite-frozen] serving ${PROJECT_ROOT} on http://${opts.host}:${opts.port} (HMR off, file watcher off)`);

let closing = false;
const shutdown = async () => {
  if (closing) return;
  closing = true;
  try {
    await server.close();
  } catch {
    // ignore
  }
  process.exit(0);
};
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
