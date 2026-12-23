import path from 'node:path'
import react from '@vitejs/plugin-react'
import autoprefixer from 'autoprefixer'
import tailwindcss from 'tailwindcss'
import { defineConfig } from 'vite'

// The admin dashboard: an ordinary single-page app (unlike the widget, which is one script).
//   npm run dev:admin   -> http://localhost:5174/admin/   (calls to /v1 are proxied to the API on :8000)
//   npm run build:admin -> backend/app/static/admin, served by the API at /admin
// Because it is served by the same server as the API, it only ever makes same-origin requests,
// which is what lets the API refuse cross-site access to /v1/admin completely.
export default defineConfig({
  root: 'src/admin',
  base: '/admin/',
  plugins: [react()],
  css: {
    postcss: {
      plugins: [tailwindcss({ config: path.resolve(import.meta.dirname, 'tailwind.admin.config.js') }), autoprefixer()],
    },
  },
  server: { port: 5174, proxy: { '/v1': 'http://localhost:8000' } },
  build: {
    outDir: path.resolve(import.meta.dirname, '../backend/app/static/admin'),
    emptyOutDir: true,
    target: 'es2022',
  },
})
