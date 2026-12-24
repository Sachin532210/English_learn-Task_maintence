import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';

// The built dashboard lives inside the FastAPI static folder and is served at
// `/` (index.html) with its hashed assets under `/static/app/`.
export default defineConfig({
  plugins: [react()],
  base: '/static/app/',
  build: {
    outDir: fileURLToPath(new URL('../app/static/app', import.meta.url)),
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/webhook': 'http://127.0.0.1:8000',
      '/health': 'http://127.0.0.1:8000',
    },
  },
});
