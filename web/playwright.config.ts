// Browser tests (plan 10 Tasks 1, 2 and 5). They run in the dev image against the composed stack
// with no key, replaying the `e2e` recording set (make check-e2e). E2E_BASE_URL is the web service
// as the dev container sees it on the front network.
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "../results/e2e/playwright.json" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://web:3000",
    trace: "retain-on-failure",
    locale: "en-US",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
