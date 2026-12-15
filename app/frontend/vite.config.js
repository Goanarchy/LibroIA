import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    allowedHosts: true,
    watch: {
      // El editor guarda de forma atómica con un directorio temporal dentro de
      // src; si el watcher intenta vigilarlo, Vite cae con EBUSY en Windows.
      ignored: ['**/.App.jsx.*', '**/*.tmpdir/**', '**/.*.tmp'],
    },
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', ws: true, changeOrigin: true },
    },
  },
})
