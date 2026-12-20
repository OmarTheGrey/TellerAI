// Screenshots and the demo video for the README, the PDF and the deck (make capture). Same stack
// as the browser tests: the composed services in replay mode, the `e2e` recording set, no key.
// Kept apart from playwright.config.ts so the test suite never records video.
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./capture",
  timeout: 600_000,
  expect: { timeout: 45_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  outputDir: "../build/capture-tmp",
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://web:3000",
    locale: "en-US",
    colorScheme: "light",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
