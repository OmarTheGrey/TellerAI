// Everything a customer reads when something goes wrong, in plain words (HANDOFF "When things
// fail"): what couldn't be done, that nothing was changed, and the next step.

import type { Autonomy } from "./types";

/** "freeze_debit_card_3892" -> "freeze debit card". */
export function actionName(tool: string): string {
  return tool
    .replace(/_\d+$/, "")
    .replace(/_/g, " ")
    .replace(/\bkb\b/i, "policy")
    .trim();
}

export const words = {
  empty:
    "Ask about a fee, a card or your account. Teller tells you before it changes anything important.",
  loading: "Teller is working on it…",
  sending: "Sending…",
  connectionLost:
    "Connection lost. Your conversation is kept and nothing will be sent twice. Reconnecting…",
  reconnected: "Back online. Your conversation is just as you left it.",
  toolDown: (tool: string) =>
    `We couldn't ${actionName(tool)} right now. Nothing was changed. You can try again in a few minutes, or ask for a person.`,
  outcomeUnknown: (tool: string) =>
    `We're checking whether "${actionName(tool)}" went through. Teller reads your record before trying again, so nothing happens twice.`,
  toolRefused: (tool: string) =>
    `Teller couldn't ${actionName(tool)}. Nothing was changed.`,
  noPolicy:
    "I don't know the answer to that, and I won't guess. Would you like to talk to a person at the bank?",
  approvalExpired: "This request expired, so nothing was changed. Ask again if you still want it.",
  approvalDeclined: "You said no, so nothing was changed.",
  waitingOperator: "Thanks. A person at the bank must also approve this. Nothing happens until they do.",
  escalated: "A person at the bank will pick this up. Your conversation is kept.",
  takeover: "A person from the bank has joined the conversation.",
  handback: "Teller is back. The person from the bank has left the conversation.",
  chatWhileApproval: "Please answer the request above first: yes or no.",
  somethingWrong: "Something went wrong on our side. Nothing was changed. Please try again.",
  askPerson: "I'd like to talk to a person, please.",
  undoMessage: (tool: string) => `Please undo this change: ${actionName(tool)}.`,
};

export const autonomyText: Record<Autonomy, { label: string; detail: string }> = {
  ask_first: {
    label: "Ask me first",
    detail: "Teller asks you before every change.",
  },
  ask_important: {
    label: "Ask for important changes",
    detail: "Changes you can undo are made, then shown with an Undo button.",
  },
  handle_it: {
    label: "Handle it",
    detail: "Changes you can undo are made, then summarized.",
  },
};

export const alwaysAsked =
  "Changes that can't be undone always need your yes and a bank employee's approval, whatever you choose.";

const PERCENT = /\d\s*%|percent/i;

/** A confidence reason as the customer sees it: never a percentage. */
export function plainReason(reason: string | undefined | null): string {
  if (!reason || PERCENT.test(reason)) return "";
  return reason;
}
