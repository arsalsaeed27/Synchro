/// <reference types="vitest/config" />
import { fileURLToPath, URL } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  build: {
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      // the two large libraries change rarely: separate files the browser can cache
      output: { manualChunks: { konva: ['konva', 'react-konva'], charts: ['recharts'] } },
    },
  },
  server: {
    port: 5173,
    // The API runs on :8000 in development (uvicorn); same-origin paths avoid CORS.
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: true,
  },
});
