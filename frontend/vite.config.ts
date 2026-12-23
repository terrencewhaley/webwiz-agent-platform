import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// `npm run dev`   : serves index.html, a fake client website used to develop the widget.
// `npm run build` : bundles the widget into ONE self-contained script, written straight into
//                   the backend's static folder so the API can serve it at /widget.js.
export default defineConfig(({ command }) => ({
  plugins: [react()],
  // Library builds don't replace this for us, and React reads it at runtime.
  define: command === 'build' ? { 'process.env.NODE_ENV': JSON.stringify('production') } : {},
  build: {
    outDir: '../backend/app/static/widget',
    emptyOutDir: true,
    target: 'es2020',
    cssCodeSplit: false,
    lib: {
      entry: 'src/widget/main.ts',
      name: 'WebWizWidget',
      formats: ['iife'], // a classic <script>, so it runs anywhere with no module support needed
      fileName: () => 'widget.js',
    },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
  },
}))
