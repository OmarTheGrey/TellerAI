// Screenshot a Grafana page from the dev container (Playwright, Chromium).
//   node scripts/grafana_shot.js <path-and-query> <out.png> [wait-ms]
// Grafana loads its plugins from its root URL (http://localhost:<GRAFANA_PORT>/), which the dev
// container can't reach; those requests are routed to the lgtm service on the compose network.
const { chromium } = require('playwright');

(async () => {
  const [, , path, out, wait] = process.argv;
  const port = process.env.GRAFANA_PORT || '3001';
  const internal = 'http://lgtm:3000';
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  // The page stays on Grafana's own origin; every request is answered from the lgtm service.
  const origin = `http://localhost:${port}`;
  await page.route(`${origin}/**`, async (route) => {
    const response = await route.fetch({ url: route.request().url().replace(origin, internal) });
    await route.fulfill({ response });
  });
  await page.goto(`${origin}${path}`);
  await page.waitForTimeout(Number(wait || 15000));
  await page.screenshot({ path: out, fullPage: false });
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
