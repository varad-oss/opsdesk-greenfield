import { defineConfig, devices } from '@playwright/test'
import { API_URL, WEB_URL } from './ports'

const root = `${__dirname}/..`

export default defineConfig({
  testDir: '.',
  outputDir: '../web/test-results',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['html', { outputFolder: '../web/playwright-report', open: 'never' }]],
  // Reduced motion: the homepage reveals content on scroll, and the screen crawl must see all of it.
  use: { baseURL: WEB_URL, trace: 'retain-on-failure', contextOptions: { reducedMotion: 'reduce' } },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  // Reuses servers that are already running, as in CI and `make dev`.
  webServer: [
    {
      command: `uv run uvicorn opsdesk.main:app --port ${new URL(API_URL).port}`,
      env: { OPSDESK_CORS_ORIGINS: WEB_URL },
      cwd: `${root}/backend`,
      url: `${API_URL}/api/v1/health`,
      reuseExistingServer: true,
    },
    {
      command: `npm run dev -- --port ${new URL(WEB_URL).port}`,
      cwd: `${root}/web`,
      env: { VITE_API_BASE_URL: API_URL },
      url: WEB_URL,
      reuseExistingServer: true,
    },
  ],
})
