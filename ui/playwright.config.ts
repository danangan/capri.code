import { defineConfig } from '@playwright/test'

// Each spec file is a journey with its own isolated app (API, worker, database and stub LLM
// server, from .claude/skills/verify-capri), so files run in parallel and tests in a file
// run in order. See e2e/README.md.
export default defineConfig({
  testDir: 'e2e',
  testMatch: '*.e2e.ts',
  fullyParallel: false,
  workers: Number(process.env.E2E_WORKERS ?? 4),
  // A slow stub reply takes 2 minutes
  timeout: 180_000,
  expect: { timeout: 10_000 },
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'e2e/report' }]],
  outputDir: 'e2e/results',
  use: {
    channel: 'chrome',
    viewport: { width: 1200, height: 800 },
    actionTimeout: 10_000,
  },
})
