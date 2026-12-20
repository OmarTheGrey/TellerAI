// make docs-pdf, second half: print build/report-pdf/report.html (filled by scripts/report_pdf.py)
// to docs/teller-project-report.pdf with Chromium, A4, page numbers in the footer.
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "../..");
const src = path.join(root, "build/report-pdf/report.html");
const out = path.join(root, "docs/teller-project-report.pdf");

const browser = await chromium.launch();
const page = await browser.newPage();
await page.goto(`file://${src}`, { waitUntil: "networkidle" });
await page.evaluate(() => document.fonts.ready);
await page.emulateMedia({ media: "print" });
await page.pdf({
  path: out,
  format: "A4",
  printBackground: true,
  preferCSSPageSize: true,
  displayHeaderFooter: true,
  headerTemplate: "<span></span>",
  footerTemplate:
    '<div style="width:100%;font-family:IBM Plex Mono,monospace;font-size:7px;color:#6f6f6f;' +
    'padding:0 18mm;display:flex;justify-content:space-between">' +
    '<span>Teller · project report</span><span class="pageNumber"></span></div>',
});
await browser.close();
console.log(`wrote ${out}`);
