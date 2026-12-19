# 174: The web app in web/

**Date:** 2026-12-19. Plan 10, Tasks 1 and 2. Contracts section 16.

**Stack:**
- Next.js 15.5 (app router), React 19, Tailwind 4, TypeScript.
- shadcn/ui components are copied into `web/components/ui/`: button, card, badge, alert, textarea and
  input, dialog, radio group. They use Radix, class-variance-authority, clsx and tailwind-merge.
- Vitest with Testing Library runs the component tests. Playwright with axe runs the browser
  tests.
- Every version is exact in `package.json` and locked in `pnpm-lock.yaml`.
- `web/pnpm-workspace.yaml` sets `minimumReleaseAge` to 14 days, so no dependency younger than two weeks was
  picked. It also keeps pnpm's store inside the `dev-node-modules` volume.
- The first resolution put these settings in `.npmrc`. pnpm 12 ignores them there, so it picked
  versions from the last few days and put its store in the repo. The lock was thrown away and
  resolved again under the policy. `pnpm install --frozen-lockfile` now checks the policy on every
  install.

**Routes:**
- `/`: the customer chat.
- `/operator`: the console.
- `/review`: document review, plus a link to the label review page.

The plan names `/review` "label review". The label review page already exists as its own host
(`make review-labels`, `hosts/review.py`), and it is the only thing allowed to write the reviewer
columns. So `/review` links to it rather than copying it. The documents that must be reviewed
before they can justify an action are listed on `/review`.

**How it talks to the host:**
- The browser calls `/api/*`. Next.js forwards that to `TELLER_API_URL` (`http://api:8000` in
  compose), so there is no cross-origin request.
- Events arrive over `EventSource` with `?wait=25`. It reconnects by itself and sends
  `Last-Event-ID`.
- Each message has a random ID. The ID never reaches a prompt, so replay is unaffected.
- A message that fails on the network is kept, shown as "not sent yet", and resent with the same
  ID until the host answers. The host answers an ID once (decision 172).
- The thread ID and unsent messages are kept in `sessionStorage`, so a reload keeps the
  customer's place.

**Words:** every customer-facing failure text is in `web/lib/words.ts`, in plain words: what
couldn't be done, that nothing was changed, and the next step. Tests import those strings rather
than copying them.

**Arabic:** each message gets `dir` from its main script (Arabic letters at least as many as Latin
ones), and `lang="ar"` when right to left. The composer uses `dir="auto"`. IDs and arguments sit in
`<bdi>`. The page chrome stays in English.

**Confidence:** a badge with High, Medium or Low and the reason. A reason that contains a
percentage is dropped rather than shown.

**Mock:** `web/lib/mock.ts` copies the host's rules in the browser, with pre-written answers. Only
the component tests and `NEXT_PUBLIC_TELLER_MOCK=1` use it. In mock mode the page says that it is
demo mode with pre-written answers.

**Compose:** the `web` service is now built from `web/Dockerfile`:
- Node 22, pinned by digest, standalone output, non-root, read-only disk.
- A health check fetches `/`.
- This replaces the placeholder service. `tests/compose/up.sh` still expects it healthy.

**Checks:**
- `scripts/check.sh` installs from the lock file, then runs `tsc` and Vitest. CI's `make check`
  therefore installs the web dependencies too, so `pr.yml` is unchanged.
- `make setup` installs them as well.
- Browser tests run with `make check-e2e`. `make a11y` runs the axe scan.

**Not built:** an Arabic version of the page chrome. Only the conversation is right to left.
