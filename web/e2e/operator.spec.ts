// The operator's side (plan 10 Task 1).
import { expect, test } from "@playwright/test";

import { flows } from "./flows";
import { newConversation, operatorSignIn, say, threadId } from "./helpers";

test("operator takes over and hands back", async ({ page, browser }) => {
  await newConversation(page);
  await say(page, flows.escalation);
  await expect(page.getByText("A person at the bank will pick this up")).toBeVisible({ timeout: 45_000 });
  const id = await threadId(page);
  const op = await (await browser.newContext()).newPage();
  await operatorSignIn(op);
  await op.getByRole("region", { name: "Conversations" }).getByRole("button", { name: id }).click();
  await op.getByRole("button", { name: "Take over" }).click();
  await expect(page.getByText("A person from the bank has joined the conversation.").first()).toBeVisible();
  await op.getByLabel("Message to the customer").fill("Hello, this is the bank. How can I help?");
  await op.getByRole("button", { name: "Send to customer" }).click();
  await expect(page.getByTestId("operator-message")).toContainText("this is the bank");
  await op.getByRole("button", { name: "Hand back to Teller" }).click();
  await expect(page.getByText(/Teller is back/)).toBeVisible();
  await expect(op.getByRole("link", { name: "Trace" })).toHaveAttribute("href", /explore/);
  await expect(op.getByRole("region", { name: "Replay" })).toBeVisible();
  await expect(op.getByRole("region", { name: "Prompt versions" })).toContainText("v001");
});

test("operator reviews a document", async ({ browser }) => {
  // Needs M4's manifest and one document added with make kb-add (make check-e2e adds it).
  const op = await (await browser.newContext()).newPage();
  await operatorSignIn(op);
  await op.goto("/review");
  const mark = op.getByRole("button", { name: /^Mark .* reviewed$/ }).first();
  await expect(mark).toBeVisible();
  const before = await op.getByRole("button", { name: /^Mark .* reviewed$/ }).count();
  await mark.click();
  await expect(op.getByRole("button", { name: /^Mark .* reviewed$/ })).toHaveCount(before - 1);
});
