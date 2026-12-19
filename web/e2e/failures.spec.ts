// Every state in "When things fail", plus loading, empty and lost connection (plan 10 Task 2).
import { expect, test } from "@playwright/test";

import { flows } from "./flows";
import { confirmIdentity, newConversation, operatorSignIn, say, tellerAnswered, threadId } from "./helpers";

test("empty state", async ({ page }) => {
  await newConversation(page);
  await expect(page.getByTestId("empty-state")).toContainText("Ask about a fee");
});

test("loading state", async ({ page }) => {
  await newConversation(page);
  await page.getByLabel("Message").fill(flows.normal);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("loading")).toHaveText("Teller is working on it…");
  await tellerAnswered(page);
});

test("a tool is down @fault", async ({ page }) => {
  // make check-e2e runs this file's @fault tests with `make break` set on FAULT.tool.
  await newConversation(page);
  await say(page, flows.toolFailure);
  await confirmIdentity(page);
  const alert = page.getByRole("alert").filter({ hasText: "couldn't" });
  await expect(alert).toContainText("Nothing was changed", { timeout: 45_000 });
  await expect(alert).toContainText(/try again|ask for a person/);
});

test("no policy found", async ({ page }) => {
  await newConversation(page);
  await say(page, flows.unknown);
  await tellerAnswered(page);
  await expect(page.getByText(/I don't know the answer to that/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Talk to a person" }).last()).toBeVisible();
});

test("connection lost keeps the place", async ({ page, context }) => {
  await newConversation(page);
  await say(page, flows.normal);
  await tellerAnswered(page);
  await context.setOffline(true);
  await page.getByLabel("Message").fill("And is it waived for students?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Connection lost" })).toBeVisible();
  await expect(page.getByTestId("pending-message")).toContainText("Not sent yet");
  await page.reload().catch(() => undefined);
  await context.setOffline(false);
  await page.goto("/");
  await expect(page.getByTestId("customer-message").first()).toContainText(flows.normal.slice(0, 20));
});

test("no action repeats after reconnect", async ({ page, context, browser }) => {
  await newConversation(page);
  // Drop the connection just as the request goes out: the browser resends with the same ID.
  let dropped = false;
  await page.route("**/api/chat", async (route) => {
    if (!dropped) {
      dropped = true;
      await route.fetch(); // the host gets it and acts once...
      await route.abort("connectionreset"); // ...but the answer never arrives
      return;
    }
    await route.continue();
  });
  await say(page, flows.freeze);
  await confirmIdentity(page);
  await tellerAnswered(page);
  const id = await threadId(page);
  const op = await (await browser.newContext()).newPage();
  await operatorSignIn(op);
  await op.getByRole("region", { name: "Conversations" }).getByRole("button", { name: id }).click();
  const replay = op.getByRole("region", { name: "Replay" });
  await expect(replay.getByText(/^Customer: /)).toHaveCount(1);
  await expect(replay.getByText(/Tool freeze_debit_card_3892: ok/)).toHaveCount(1);
  void context;
});

test("a write whose outcome is unknown is being checked @fault-timeout", async ({ page }) => {
  // make check-e2e sets a timeout fault on freeze_debit_card_3892 for this test.
  await newConversation(page);
  await say(page, flows.freeze);
  await confirmIdentity(page);
  await expect(page.getByRole("alert").filter({ hasText: "checking whether" })).toContainText(
    "before trying again",
    { timeout: 45_000 },
  );
});
