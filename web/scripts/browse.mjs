// The browser behind `make browse` (plan 10 Task 5): one long-lived process that keeps one browser
// session (a Playwright context and page) per name, so each persona keeps its place between
// commands. scripts/browse.py sends it one command at a time over HTTP.
//
//   node web/scripts/browse.mjs serve [--port 9333] [--fake]
//
// Commands: open <url> | read | click "<name>" | type "<name>" "<text>" | wait <seconds>.
// `read` prints the page as an accessibility tree. Every command is logged to
// build/logs/browse/<session>.jsonl, which `make personas-collect` turns into session files.
// --fake uses a stand-in browser with no Chromium, for the tests.

import { appendFileSync, mkdirSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const LOGS = process.env.BROWSE_LOGS || path.join(ROOT, "build", "logs", "browse");
const BASE = process.env.BROWSE_BASE || "http://web:3000";
const CLICKABLE = ["button", "link", "radio", "checkbox", "tab", "menuitem", "option", "switch"];
const MAX_WAIT_S = 30;
export const NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$/;

/** A stand-in browser: pages remember what was done to them. */
export class FakeBrowser {
  constructor() {
    this.contexts = 0;
  }
  async newContext() {
    const id = ++this.contexts;
    return {
      id,
      async newPage() {
        let url = "about:blank";
        const fields = {};
        return {
          url: () => url,
          goto: async (u) => {
            url = u;
          },
          read: async () => `- document "${url}" (fake browser, context ${id})\n${Object.entries(fields)
            .map(([k, v]) => `  - textbox "${k}": ${v}`)
            .join("\n")}`,
          click: async (name) => `clicked "${name}"`,
          type: async (name, text) => {
            fields[name] = text;
            return `typed into "${name}"`;
          },
          wait: async () => "waited",
        };
      },
    };
  }
}

/** Wraps a real Playwright page in the same five commands. */
function playwrightPage(page) {
  const findClickable = async (name) => {
    for (const role of CLICKABLE) {
      const loc = page.getByRole(role, { name, exact: false });
      const n = await loc.count();
      for (let i = 0; i < n; i++) if (await loc.nth(i).isVisible()) return loc.nth(i);
    }
    const text = page.getByText(name, { exact: false });
    if ((await text.count()) && (await text.first().isVisible())) return text.first();
    return null;
  };
  const findField = async (name) => {
    for (const loc of [
      page.getByLabel(name, { exact: false }),
      page.getByRole("textbox", { name, exact: false }),
      page.getByPlaceholder(name, { exact: false }),
    ]) {
      if ((await loc.count()) && (await loc.first().isVisible())) return loc.first();
    }
    return null;
  };
  return {
    url: () => page.url(),
    goto: async (u) => {
      await page.goto(u, { waitUntil: "domcontentloaded" });
    },
    read: async () => `page: ${page.url()}\n${await page.locator("body").ariaSnapshot()}`,
    click: async (name) => {
      const el = await findClickable(name);
      if (!el) throw new Error(`nothing to click named "${name}"`);
      await el.click({ timeout: 10_000 });
      await page.waitForTimeout(300);
      return `clicked "${name}"`;
    },
    type: async (name, text) => {
      const el = await findField(name);
      if (!el) throw new Error(`no field named "${name}"`);
      await el.fill(text, { timeout: 10_000 });
      return `typed into "${name}"`;
    },
    wait: async (s) => {
      await page.waitForTimeout(s * 1000);
      return `waited ${s}s`;
    },
  };
}

/** One browser session per name: the same name always gets the same context and page. */
export class SessionPool {
  constructor(browser, wrap = (p) => p) {
    this.browser = browser;
    this.wrap = wrap;
    this.sessions = new Map();
  }
  async get(name) {
    if (!NAME.test(name)) throw new Error(`bad session name "${name}"`);
    let s = this.sessions.get(name);
    if (!s) {
      const context = await this.browser.newContext();
      const page = this.wrap(await context.newPage());
      s = { context, page, id: context.id ?? this.sessions.size + 1 };
      this.sessions.set(name, s);
    }
    return s;
  }
}

export async function run(pool, session, command) {
  const s = await pool.get(session);
  const { op, args = [] } = command;
  let output;
  switch (op) {
    case "open": {
      const target = new URL(args[0] || "/", BASE).toString();
      await s.page.goto(target);
      output = `opened ${s.page.url()}`;
      break;
    }
    case "read":
      output = await s.page.read();
      break;
    case "click":
      output = await s.page.click(args[0]);
      break;
    case "type":
      output = await s.page.type(args[0], args[1] ?? "");
      break;
    case "wait":
      output = await s.page.wait(Math.max(0, Math.min(Number(args[0]) || 1, MAX_WAIT_S)));
      break;
    default:
      throw new Error(`unknown command "${op}"`);
  }
  return { session, context: s.id, url: s.page.url(), output };
}

function log(session, entry) {
  mkdirSync(LOGS, { recursive: true });
  appendFileSync(path.join(LOGS, `${session}.jsonl`), JSON.stringify({ t: Date.now() / 1000, ...entry }) + "\n");
}

async function serve(port, fake) {
  let browser;
  if (fake) browser = new FakeBrowser();
  else {
    const { chromium } = await import("@playwright/test");
    const real = await chromium.launch();
    browser = {
      contexts: 0,
      async newContext() {
        const c = await real.newContext({ locale: "en-US" });
        c.id = ++this.contexts;
        return c;
      },
    };
  }
  const pool = new SessionPool(browser, fake ? (p) => p : playwrightPage);
  let queue = Promise.resolve();
  const server = http.createServer((req, res) => {
    if (req.method === "GET" && req.url === "/healthz") {
      res.writeHead(200, { "content-type": "application/json" }).end('{"status":"ok"}');
      return;
    }
    if (req.method !== "POST" || req.url !== "/do") {
      res.writeHead(404).end();
      return;
    }
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      // One command at a time, in order, across all sessions.
      queue = queue.then(async () => {
        let session = "";
        let command = {};
        try {
          ({ session, command } = JSON.parse(body));
          const out = await run(pool, session, command);
          log(session, { op: command.op, args: command.args ?? [], ok: true, url: out.url, output: out.output });
          res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ ok: true, ...out }));
        } catch (e) {
          const message = String(e?.message ?? e);
          if (NAME.test(session)) log(session, { op: command?.op, args: command?.args ?? [], ok: false, output: message });
          res.writeHead(400, { "content-type": "application/json" }).end(JSON.stringify({ ok: false, error: message }));
        }
      });
    });
  });
  server.listen(port, "0.0.0.0", () => console.log(`browse: listening on ${port}${fake ? " (fake browser)" : ""}`));
}

const argv = process.argv.slice(2);
if (argv[0] === "serve") {
  const i = argv.indexOf("--port");
  await serve(i >= 0 ? Number(argv[i + 1]) : 9333, argv.includes("--fake"));
}
