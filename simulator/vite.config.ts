import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { simBridgePlugin } from './server/bridgePlugin';

export default defineConfig({
  plugins: [react(), simBridgePlugin()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
  optimizeDeps: {
    exclude: ['@dimforge/rapier3d-compat'],
  },
  build: {
    target: 'es2022',
    sourcemap: false,
  },
});
