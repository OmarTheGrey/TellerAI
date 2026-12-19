# 146: Repair of M4's row-level security checks (PostgreSQL 17)

**Date:** 2026-12-19. **Procedure:** A17 (`spec/04-runbook.md` section 6).
**Patch:** `build/repairs/M4-pg17-booleans.patch`.

## What the checks test
- `rls_catalog`: row-level security is enabled (and forced, when `teller_app` owns the table) on
  `app.customer_memory`, and `teller_app` is neither a superuser nor able to bypass it.
- `rls_data`: inserts one row for each of two customers as the owner, then, signed in as one customer
  through `teller_app`, reads one own row and none of the other customer's.

## Why they can't pass on this host
The stack's database is `postgres:17.12`.
1. In PostgreSQL 17, `'rls=' || relrowsecurity` writes the boolean as `true`/`false`. The check greps
   for `t`/`f` (`^rls=t,`, `^role=f,f$`, `^rls=t,t$`). On this database the catalog reads
   `rls=true,true` and `role=false,false`: security is on, and the check still reports it off.
2. `rls_data`'s helper function appends `'now() + interval ''30 days'''` to a `text[]`. PostgreSQL
   reads that untyped literal as an array and stops with "malformed array literal", so the probe
   never runs for a table with an `expires_at` column, which this table must have.

## The corrected test
- The three greps accept either spelling: `(t|true)` and `(f|false)`.
- The literal is typed: `'now() + interval ''30 days'''::text`.
- Every condition is the same: RLS enabled, forced when the app role owns the table, an app role
  that isn't a superuser and can't bypass RLS, a policy on a per-transaction setting, an
  `expires_at` column, `other=0` and `own=1`.
- Run by hand against the stack's database with the patch, the probe prints `own=1`, `other=0`.
