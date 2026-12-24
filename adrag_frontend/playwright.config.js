import { defineConfig } from '@playwright/test';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const port = Number(process.env.ADRAG_E2E_PORT || 31927);
const executablePath = process.env.ADRAG_E2E_BROWSER_PATH;

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: true,
  workers: 2,
  timeout: 20000,
  reporter: 'list',
  outputDir: join(tmpdir(), `werag-playwright-${process.pid}`),
  metadata: { projectVariant: 'voucher' },
  globalSetup: './tests/e2e/serveBuild.js',
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    browserName: 'chromium',
    viewport: { width: 1440, height: 900 },
    launchOptions: executablePath ? { executablePath } : {},
  },
});
