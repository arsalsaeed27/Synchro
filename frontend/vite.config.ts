/// <reference types="vitest/config" />
import { fileURLToPath, URL } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// where the API is in development; override when port 8000 is taken
const API = process.env.SYNCHRO_API ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  build: {
    chunkSizeWarningLimit: 900, // Three.js, loaded only with the 3D view
    rollupOptions: {
      // the two large libraries change rarely: separate files the browser can cache
      output: {
        manualChunks: { konva: ['konva', 'react-konva'], charts: ['recharts'], three: ['three'] },
      },
    },
  },
  server: {
    port: 5173,
    // The API runs on :8000 in development (uvicorn); same-origin paths avoid CORS.
    proxy: {
      '/api': API,
      '/ws': { target: API.replace(/^http/, 'ws'), ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: true,
    // the geometry tests on the real networks are CPU-heavy and slow the files beside them
    testTimeout: 30_000,
  },
});
