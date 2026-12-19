// The accessibility scan (plan 10 Task 5): axe on each page and on the approval and confidence
// elements. Any serious or critical issue fails. Results go to results/a11y/.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";

import { flows } from "./flows";
import { newConversation, operatorSignIn, say, tellerAnswered } from "./helpers";

const OUT = path.resolve(process.cwd(), "../results/a11y"); // cwd is web/

async function scan(page: Page, name: string) {
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const serious = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  mkdirSync(OUT, { recursive: true });
  writeFileSync(
    path.join(OUT, `${name}.json`),
    JSON.stringify(
      {
        page: name,
        url: page.url(),
        violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, help: v.help })),
        serious: serious.length,
        passes: r.passes.length,
      },
      null,
      1,
    ),
  );
  expect(serious, serious.map((v) => `${v.id}: ${v.help}`).join("\n")).toEqual([]);
}

test("customer page has no serious accessibility issue", async ({ page }) => {
  await newConversation(page);
  await scan(page, "customer-empty");
  await say(page, flows.normal);
  await tellerAnswered(page);
  await scan(page, "customer-reply");
});

test("approval and confidence elements have no serious accessibility issue", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.approval);
  await expect(page.getByRole("group", { name: /Teller wants to/ })).toBeVisible({ timeout: 45_000 });
  await scan(page, "customer-approval");
  await page.getByRole("button", { name: "Settings" }).click();
  await scan(page, "customer-settings");
});

test("operator and review pages have no serious accessibility issue", async ({ page }) => {
  await operatorSignIn(page);
  await scan(page, "operator");
  await page.goto("/review");
  await scan(page, "review");
});
