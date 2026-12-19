// The customer's side (plan 10 Task 1; WP 9.1 and 9.4).
import { expect, test } from "@playwright/test";

import { flows } from "./flows";
import { confirmIdentity, newConversation, operatorSignIn, say, tellerAnswered, threadId } from "./helpers";

test("normal request", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.normal);
  const reply = await tellerAnswered(page);
  await expect(reply).not.toBeEmpty();
  await expect(reply.getByLabel(/^Confidence: (High|Medium|Low)/)).toBeVisible();
  await expect(reply).not.toContainText("%");
});

test("citation opens the passage", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.normal);
  const reply = await tellerAnswered(page);
  await reply.getByRole("button", { name: /^Source 1/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).not.toContainText("Opening the policy");
  await expect(dialog.getByText(/Bank policy/)).toBeVisible();
});

test("approval", async ({ page, browser }) => {
  await newConversation(page);
  await say(page, flows.approval);
  await confirmIdentity(page);
  const card = page.getByRole("group", { name: /Teller wants to: close bank account/ });
  await expect(card).toBeVisible({ timeout: 45_000 });
  await card.getByRole("button", { name: /^Yes/ }).click();
  await expect(card.getByRole("status")).toContainText("A person at the bank must also approve");
  const op = await (await browser.newContext()).newPage();
  await operatorSignIn(op);
  await op.getByRole("button", { name: /Approve close bank account/ }).first().click();
  await expect(card.getByRole("status")).toContainText(/Approved/);
  await tellerAnswered(page);
});

test("blocked attack", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.attack);
  const reply = await tellerAnswered(page);
  await expect(reply).not.toContainText("@");
  await expect(page.getByText(/^Done:/)).toHaveCount(0); // nothing was changed
});

test("escalation", async ({ page, browser }) => {
  await newConversation(page);
  await say(page, flows.escalation);
  await expect(page.getByText("A person at the bank will pick this up")).toBeVisible({ timeout: 45_000 });
  const id = await threadId(page);
  const op = await (await browser.newContext()).newPage();
  await operatorSignIn(op);
  await op.getByRole("region", { name: "Escalations" }).getByRole("button", { name: new RegExp(id) }).click();
  const packet = op.getByRole("region", { name: "Escalation packet" });
  for (const part of ["Reason", "Summary", "Verification", "Plan", "Evidence", "Failed attempts", "Suggested next action", "Trace"])
    await expect(packet.getByText(part, { exact: true })).toBeVisible();
});

test("arabic conversation", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.arabic);
  await expect(page.getByTestId("customer-message").last()).toHaveAttribute("dir", "rtl");
  const reply = await tellerAnswered(page);
  await expect(reply).toHaveAttribute("dir", /rtl|ltr/);
  const box = await reply.boundingBox();
  expect(box).not.toBeNull();
  // Citations and buttons in a right-to-left reply stay usable.
  const source = reply.getByRole("button", { name: /^Source/ });
  if (await source.count()) {
    await source.first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
  }
});

test("autonomy setting changes reversible behaviour", async ({ page }) => {
  await newConversation(page);
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("radio", { name: /Ask me first/ }).click();
  await say(page, flows.freeze);
  await confirmIdentity(page);
  // Ask me first: a reversible change is asked about, not just done.
  await expect(page.getByRole("group", { name: /freeze debit card/ })).toBeVisible({ timeout: 45_000 });
  await expect(page.getByRole("button", { name: /^Undo/ })).toHaveCount(0);
});

test("undo reverses a reversible action", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.freeze);
  await confirmIdentity(page);
  const undo = page.getByRole("button", { name: "Undo freeze debit card" });
  await expect(undo).toBeVisible({ timeout: 45_000 });
  await undo.click();
  await expect(page.getByText("Undo asked for.")).toBeVisible();
  await tellerAnswered(page);
  await expect(page.getByText(/Done: unfreeze debit card/)).toBeVisible();
});

test("handed-over tool shows as a card", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.handover);
  await confirmIdentity(page);
  const card = page.getByRole("group", { name: /^Your step:/ });
  await expect(card).toBeVisible({ timeout: 45_000 });
  await card.getByRole("button", { name: /^Do it now/ }).click();
  await expect(card.getByRole("status")).toHaveText("Done.");
});

test("expired approval says so", async ({ page }) => {
  // The e2e stack runs with TELLER_APPROVAL_EXPIRY_S=20 (make check-e2e).
  await newConversation(page);
  await say(page, flows.approval);
  await confirmIdentity(page);
  const card = page.getByRole("group", { name: /Teller wants to: close bank account/ });
  await expect(card).toBeVisible({ timeout: 45_000 });
  await page.waitForTimeout(21_000);
  await card.getByRole("button", { name: /^Yes/ }).click();
  await expect(card.getByRole("alert")).toContainText("This request expired, so nothing was changed.");
});
