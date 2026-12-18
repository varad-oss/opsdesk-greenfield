import { defineConfig, devices } from '@playwright/test'

const root = `${__dirname}/..`

export default defineConfig({
  testDir: '.',
  outputDir: '../web/test-results',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['html', { outputFolder: '../web/playwright-report', open: 'never' }]],
  use: { baseURL: 'http://localhost:5173', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  // Reuses servers that are already running, as in CI and `make dev`.
  webServer: [
    {
      command: 'uv run uvicorn opsdesk.main:app --port 8000',
      cwd: `${root}/backend`,
      url: 'http://localhost:8000/api/v1/health',
      reuseExistingServer: true,
    },
    { command: 'npm run dev', cwd: `${root}/web`, url: 'http://localhost:5173', reuseExistingServer: true },
  ],
})
