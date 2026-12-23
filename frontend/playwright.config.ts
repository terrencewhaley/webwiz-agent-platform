import { defineConfig } from '@playwright/test'

// Real-browser tests. They use the Google Chrome already installed on this machine
// (channel: 'chrome'), so no separate browser download is needed.
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  reporter: [['list']],
  use: {
    baseURL: 'http://localhost:5199',
    channel: 'chrome',
    headless: true,
    viewport: { width: 1280, height: 800 },
    // Headless Chrome needs software rendering switched on for WebGL (the 3D login backdrop).
    launchOptions: { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] },
  },
  // --bypass-lock: Vite 8 refuses a second dev server per project, which would make these tests
  // fail whenever you already have `npm run dev` open.
  webServer: [
    { command: 'npm run dev -- --port 5199 --strictPort --bypass-lock', url: 'http://localhost:5199', reuseExistingServer: false, timeout: 60_000 },
    { command: 'npm run dev:admin -- --port 5198 --strictPort --bypass-lock', url: 'http://localhost:5198/admin/', reuseExistingServer: false, timeout: 60_000 },
  ],
})
