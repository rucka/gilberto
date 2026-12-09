import { defineConfig, devices } from '@playwright/test'

// Production build + `next start`, Chromium only (ported from pair).
export default defineConfig({
  testMatch: '**/*.e2e.test.ts',
  retries: 1,
  use: { baseURL: 'http://localhost:3123' },
  webServer: {
    command: 'pnpm next build && pnpm next start -p 3123',
    port: 3123,
    timeout: 180_000,
    reuseExistingServer: !process.env.CI,
  },
  projects: [{ name: 'chromium', use: devices['Desktop Chrome'] }],
})
