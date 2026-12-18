import { defineConfig } from 'vite'

// Dev server runs on localhost only. /api is proxied to the local FastAPI backend.
// Production build is written to ui/dist (relative to this folder).
export default defineConfig({
  server: {
    host: 'localhost',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
