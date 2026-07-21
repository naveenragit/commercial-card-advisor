import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  outputDir: "./test-results",
  fullyParallel: true,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:4178",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "desktop-chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
    {
      name: "mobile-chromium",
      use: { ...devices["Pixel 7"] },
    },
  ],
  webServer: {
    command: "npx --yes --package node@24 --call \"npm run build && npm start\"",
    url: "http://127.0.0.1:4178/healthz",
    env: {
      PORT: "4178",
      BACKEND_ORIGIN: "http://127.0.0.1:4199",
      FRONTEND_ORIGIN: "http://127.0.0.1:4178",
      MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY: "playwright-signing-key-at-least-32-bytes",
    },
    reuseExistingServer: false,
    timeout: 180_000,
  },
});