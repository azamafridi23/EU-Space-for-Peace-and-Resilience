import { copyFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// MapLibre's Web Worker must be served as an untouched static file: Vite injects
// `/@vite/client` into JS it serves from node_modules, which crashes inside a worker
// and leaves the map blank. Copy the self-contained worker into public/ on every dev
// start and build so it always matches the installed maplibre-gl version.
// TacticalMap.tsx points MapLibre at it with setWorkerUrl().
function copyMaplibreWorker(): Plugin {
  return {
    name: 'copy-maplibre-worker',
    buildStart() {
      copyFileSync(
        fileURLToPath(
          new URL('./node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs', import.meta.url),
        ),
        fileURLToPath(new URL('./public/maplibre-gl-worker.mjs', import.meta.url)),
      )
    },
  }
}

export default defineConfig({
  plugins: [copyMaplibreWorker(), react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/static': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
