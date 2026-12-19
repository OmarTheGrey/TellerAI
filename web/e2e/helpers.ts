import { type Page, expect } from "@playwright/test";

import { OPERATOR_KEY } from "./flows";

export async function newConversation(page: Page) {
  await page.goto("/");
  await page.evaluate(() => sessionStorage.clear());
  await page.goto("/");
  await expect(page.getByTestId("empty-state")).toBeVisible();
}

export async function say(page: Page, text: string) {
  await page.getByLabel("Message").fill(text);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("customer-message").last()).toContainText(text.slice(0, 20));
}

export async function tellerAnswered(page: Page) {
  await expect(page.getByTestId("loading")).toHaveCount(0, { timeout: 45_000 });
  return page.getByTestId("teller-message").last();
}

export async function operatorSignIn(page: Page) {
  await page.goto("/operator");
  await page.getByLabel("Password").fill(OPERATOR_KEY);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Teller operator console" })).toBeVisible();
}

export async function threadId(page: Page): Promise<string> {
  return page.evaluate(() => JSON.parse(sessionStorage.getItem("teller.thread") || "{}").threadId);
}

/** The identity check is confirmed by the customer alone (decision 177); flows that verify say
 * yes to it when asked. */
export async function confirmIdentity(page: Page) {
  const yes = page.getByRole("button", { name: "Yes, record that your identity was checked" });
  try {
    await yes.waitFor({ timeout: 45_000 });
  } catch {
    return; // not asked in this flow
  }
  await yes.click();
}
