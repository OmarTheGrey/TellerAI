// make deck, second half: print build/deck/deck.html (filled by scripts/deck.py) to teller-deck.pdf,
// one 1280 x 720 page a slide. Fails if a slide's content runs over its page.
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const out = path.join(root, "teller-deck.pdf");

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
await page.goto(`file://${path.join(root, "build/deck/deck.html")}`, { waitUntil: "networkidle" });
await page.evaluate(() => document.fonts.ready);
const over = await page.evaluate(() =>
  [...document.querySelectorAll("section")].flatMap((s, i) => {
    const foot = s.querySelector("footer");
    const limit = foot ? foot.getBoundingClientRect().top : s.getBoundingClientRect().bottom;
    const low = [...s.children]
      .filter((c) => c !== foot && getComputedStyle(c).position !== "absolute")
      .reduce((m, c) => Math.max(m, c.getBoundingClientRect().bottom), 0);
    return low > limit ? [`slide ${i + 1}: ${Math.round(low - limit)}px over`] : [];
  }),
);
if (over.length) {
  console.error(over.join("\n"));
  process.exitCode = 1;
}
await page.pdf({ path: out, width: "1280px", height: "720px", printBackground: true });
await browser.close();
console.log(`wrote ${out}`);
