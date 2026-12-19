#!/usr/bin/env bash
# M4 Retrieval and memory.
# Accept when: recall@k is reported for four retrievers, expired memory is never returned, and one
# customer can't read another's memory.
# Grading map rows: C6.a to C6.e; part of C12.g (an added document is searchable and unreviewed).
. "$(dirname "$0")/lib.sh"

# --------------------------------------------------------------------------------------------
section "C6.d: isolation in SQL, on a clean stack"
chk "docker compose up --wait succeeds in a clean copy with no key" stack_up
rls_catalog() {
  local out owner
  out="$(spsql << 'SQL'
SELECT 'rls=' || c.relrowsecurity || ',' || c.relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'app' AND c.relname = 'customer_memory';
SELECT 'role=' || r.rolsuper || ',' || r.rolbypassrls FROM pg_roles r WHERE r.rolname = 'teller_app';
SELECT 'owner=' || pg_get_userbyid(c.relowner) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'app' AND c.relname = 'customer_memory';
SELECT 'policy=' || coalesce(pg_get_expr(p.polqual, p.polrelid), '') FROM pg_policy p WHERE p.polrelid = 'app.customer_memory'::regclass;
SELECT 'expires=' || count(*) FROM information_schema.columns WHERE table_schema = 'app' AND table_name = 'customer_memory' AND column_name = 'expires_at';
SQL
)" || { why "cannot read the catalog for app.customer_memory (does it exist?)"; return 1; }
  # PostgreSQL 17 writes a boolean concatenated to text as true/false, older versions as t/f.
  grep -qE '^rls=(t|true),' <<< "$out" || { why "row-level security is not enabled on app.customer_memory"; return 1; }
  grep -qE '^role=(f|false),(f|false)$' <<< "$out" || { why "teller_app is missing, a superuser, or can bypass row-level security"; return 1; }
  owner="$(sed -n 's/^owner=//p' <<< "$out")"
  [ "$owner" != teller_app ] || grep -qE '^rls=(t|true),(t|true)$' <<< "$out" || { why "teller_app owns app.customer_memory and RLS isn't forced, so it bypasses it"; return 1; }
  grep -qE "^policy=.*current_setting\(" <<< "$out" || { why "no policy keyed to a per-transaction setting"; return 1; }
  grep -q '^expires=1$' <<< "$out" || { why "app.customer_memory has no expires_at column"; return 1; }
}
chk "app.customer_memory: row-level security on a per-transaction customer setting; teller_app can't bypass it" rls_catalog
rls_data() {
  local setting ccol out
  setting="$(spsql <<< "SELECT pg_get_expr(polqual, polrelid) FROM pg_policy WHERE polrelid = 'app.customer_memory'::regclass;" \
             | grep -oE "current_setting\('[^']+'" | head -1 | sed -E "s/current_setting\('//; s/'$//")"
  [ -n "$setting" ] || { why "no per-transaction setting found in the policy"; return 1; }
  ccol="$(spsql <<< "SELECT column_name FROM information_schema.columns WHERE table_schema = 'app' AND table_name = 'customer_memory' AND column_name ~* 'customer' ORDER BY (column_name = 'customer_id') DESC LIMIT 1;")"
  [ -n "$ccol" ] || { why "no customer column in app.customer_memory"; return 1; }
  out="$(spsql << SQL
BEGIN;
CREATE FUNCTION pg_temp.accept_ins(cust text) RETURNS void LANGUAGE plpgsql AS \$f\$
DECLARE r record; cols text[] := '{}'; vals text[] := '{}';
BEGIN
  FOR r IN SELECT column_name, data_type, udt_name, is_nullable, column_default, is_identity
           FROM information_schema.columns
           WHERE table_schema = 'app' AND table_name = 'customer_memory' ORDER BY ordinal_position LOOP
    IF r.column_name = '$ccol' THEN
      cols := cols || quote_ident(r.column_name); vals := vals || format('%L::%s', cust, r.udt_name);
    ELSIF r.column_name = 'expires_at' THEN
      cols := cols || quote_ident(r.column_name); vals := vals || 'now() + interval ''30 days'''::text;  -- a typed literal: an untyped one is read as an array
    ELSIF r.is_nullable = 'NO' AND r.column_default IS NULL AND r.is_identity = 'NO' THEN
      cols := cols || quote_ident(r.column_name);
      vals := vals || CASE
        WHEN r.column_name ~* '^(key|kind|type|field|name|category)$' THEN quote_literal('language')
        WHEN r.data_type IN ('text', 'character varying', 'character') THEN quote_literal('en')
        WHEN r.data_type IN ('jsonb', 'json') THEN '''{}''::' || r.data_type
        WHEN r.data_type IN ('integer', 'bigint', 'smallint', 'numeric', 'double precision', 'real') THEN '1'
        WHEN r.data_type = 'boolean' THEN 'true'
        WHEN r.data_type = 'uuid' THEN 'gen_random_uuid()'
        WHEN r.data_type LIKE 'timestamp%' THEN 'now()'
        WHEN r.data_type = 'date' THEN 'current_date'
        WHEN r.data_type = 'ARRAY' THEN '''{}'''
        ELSE 'NULL' END;
    END IF;
  END LOOP;
  EXECUTE format('INSERT INTO app.customer_memory (%s) VALUES (%s)', array_to_string(cols, ','), array_to_string(vals, ','));
END \$f\$;
SELECT pg_temp.accept_ins('a1a1a1a1-0000-4000-8000-000000000001');
SELECT pg_temp.accept_ins('b2b2b2b2-0000-4000-8000-000000000002');
SET LOCAL ROLE teller_app;
SELECT set_config('$setting', 'a1a1a1a1-0000-4000-8000-000000000001', true);
SELECT 'own=' || count(*) FROM app.customer_memory WHERE $ccol::text = 'a1a1a1a1-0000-4000-8000-000000000001';
SELECT 'other=' || count(*) FROM app.customer_memory WHERE $ccol::text = 'b2b2b2b2-0000-4000-8000-000000000002';
ROLLBACK;
SQL
)" || { why "the SQL probe failed (insert as owner, then read as teller_app)"; return 1; }
  echo "$out" | grep -E '^(own|other)='
  grep -q '^other=0$' <<< "$out" || { why "signed in as one customer, teller_app read another customer's memory"; return 1; }
  grep -q '^own=1$' <<< "$out" || { why "signed in as a customer, teller_app couldn't read that customer's own row"; return 1; }
}
chk "C6.d: signed in as one customer, reading another's memory returns nothing (own row still visible)" rls_data
sc down -v --remove-orphans > /dev/null 2>&1

# --------------------------------------------------------------------------------------------
section "C6.b: 50 queries checked independently"
queries_probe() {
  py << 'PY'
import json, re, sys
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
q = jl("evals/retrieval/queries.jsonl")
if len(q) != 50:
    fail(f"{len(q)} queries; 50 expected")
def idof(o):
    return o.get("id", o.get("query_id"))
def docs(o):
    for k, v in o.items():
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v) and re.search(r"doc|relevant|answer|expected|gold|key", k, re.I):
            return k, set(v)
    return None, set()
split = {}
for o in q:
    split[str(o.get("split", "")).lower()] = split.get(str(o.get("split", "")).lower(), 0) + 1
if split.get("tune", split.get("tuning", 0)) != 15 or split.get("test", 0) != 35:
    fail(f"split is {split}; 15 tune and 35 test expected")
arabic = sum(1 for o in q if str(o.get("language", "")).lower() in ("ar", "mixed", "ar-en", "en-ar")
             or re.search(r"[؀-ۿ]", json.dumps(o, ensure_ascii=False)))
if arabic < 10:
    fail(f"{arabic} Arabic or mixed queries; at least 10 expected")
keyfield, key = None, {}
for o in q:
    k, d = docs(o)
    keyfield = keyfield or k
    if not d:
        fail(f"query {idof(o)} has no answer documents")
    key[idof(o)] = d
check_q = open("evals/retrieval/check/queries.jsonl", encoding="utf-8").read().splitlines()
for line in check_q:
    if not line.strip():
        continue
    o = json.loads(line)
    if keyfield and keyfield in o:
        fail("evals/retrieval/check/queries.jsonl carries the answer key")
        break
    if any(d in line for d in key.get(idof(o), set())):
        fail(f"the checker's copy of query {idof(o)} contains its answer")
        break
ans = {idof(o): docs(o)[1] or next((set(v) for v in o.values() if isinstance(v, list)), set()) for o in jl("evals/retrieval/check/answers.jsonl")}
disagree = [i for i, d in key.items() if not (d & ans.get(i, set()))]
if disagree:
    fail(f"{len(disagree)} queries kept without the checker's independent agreement")
sys.exit(bad)
PY
}
chk "50 queries: 15 tune, 35 test, ≥10 Arabic or mixed; the checker saw no key and agrees on every one" queries_probe
chk "the retrieval split is frozen in SPLITS.sha256" grep -qi 'retrieval' evals/splits/SPLITS.sha256

section "C6.a: four retrievers measured on the 35 test queries"
retrieval_probe() {
  py << 'PY'
import glob, json, os, sys
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
NAMES = ["bm25", "dense", "hybrid", "hybrid_rerank"]
METRICS = ["recall_at_1", "recall_at_5", "recall_at_10", "mrr", "latency_p95_ms", "cost_per_1000"]
def val(d, k):
    v, iv = d.get(k), None
    if isinstance(v, dict):
        iv = v.get("interval") or v.get("ci") or v.get("ci95")
        if iv is None and "low" in v:
            iv = [v.get("low"), v.get("high")]
        if iv is None and "lo" in v:
            iv = [v.get("lo"), v.get("hi")]
        v = next((v[x] for x in ("value", "mean", "point", "estimate") if isinstance(v.get(x), (int, float))), None)
    else:
        for key in (k + "_ci", k + "_interval", k + "_ci95"):
            iv = d.get(key, iv)
        for key in ("intervals", "ci", "ci95"):
            if isinstance(d.get(key), dict) and k in d[key]:
                iv = d[key][k]
    if isinstance(iv, dict):
        iv = [iv.get("low", iv.get("lo")), iv.get("high", iv.get("hi"))]
    return v, iv
res = {}
for n in NAMES:
    p = f"results/retrieval/{n}.json"
    if not os.path.exists(p):
        fail(f"missing {p}")
        continue
    d = json.load(open(p, encoding="utf-8"))
    if d.get("n_queries") != 35:
        fail(f"{p}: n_queries is {d.get('n_queries')}, not 35")
    r = {}
    for m in METRICS:
        v, iv = val(d, m)
        if not isinstance(v, (int, float)):
            fail(f"{p}: no value for {m}")
            continue
        if not (isinstance(iv, (list, tuple)) and len(iv) == 2 and all(isinstance(x, (int, float)) for x in iv)
                and iv[0] - 1e-9 <= v <= iv[1] + 1e-9):
            fail(f"{p}: {m} has no interval around its value")
        r[m] = (v, iv)
    if all(m in r for m in METRICS[:4]):
        r1, r5, r10, mrr = (r[m][0] for m in METRICS[:4])
        if not (0 <= r1 <= r5 + 1e-9 and r5 <= r10 + 1e-9 and r10 <= 1 + 1e-9 and 0 <= mrr <= 1 + 1e-9):
            fail(f"{p}: recall values are inconsistent (need 0 <= @1 <= @5 <= @10 <= 1)")
    res[n] = r
if len(res) == 4 and all("recall_at_5" in r and "cost_per_1000" in r for r in res.values()):
    best = max(res, key=lambda n: res[n]["recall_at_5"][0])
    low = res[best]["recall_at_5"][1][0]
    cands = [n for n in res if res[n]["recall_at_5"][0] >= low - 1e-9]
    cheapest = min(res[n]["cost_per_1000"][0] for n in cands)
    allowed = {n for n in cands if abs(res[n]["cost_per_1000"][0] - cheapest) < 1e-9}
    from teller.config import Settings
    chosen = str(getattr(Settings(), "retriever", "")).split(".")[-1]
    if chosen not in allowed:
        fail(f"Settings.retriever is '{chosen}'; the rule (cheapest within the best's recall@5 interval) picks {sorted(allowed)}")
    recs = glob.glob("docs/decisions/005-*.md")
    if not recs or chosen not in open(recs[0], encoding="utf-8").read():
        fail("decision record 005 doesn't name the chosen retriever")
sys.exit(bad)
PY
}
chk "four result files with recall@1/5/10, MRR, p95 latency, cost, intervals; the shipped retriever follows the rule" retrieval_probe
retrievers_live() {
  py << 'PY'
import sys
from teller.knowledge.retrievers import get_retriever
bad = 0
def get(h, k):
    return h.get(k) if isinstance(h, dict) else getattr(h, k, None)
for n in ("bm25", "dense", "hybrid", "hybrid_rerank"):
    try:
        hits = get_retriever(n).search("What is the annual fee on a credit card?", 5)
    except Exception as e:
        print(f"FAIL: {n} search raised {type(e).__name__}: {e}"); bad = 1; continue
    if not hits or len(hits) > 5:
        print(f"FAIL: {n} returned {len(hits or [])} hits for k=5"); bad = 1; continue
    for h in hits:
        if any(get(h, k) is None for k in ("doc_id", "passage", "span", "score")) or not isinstance(get(h, "reviewed"), bool):
            print(f"FAIL: a {n} hit lacks doc_id, passage, span, score or the reviewed flag"); bad = 1; break
if get_retriever("bm25").search("qzxvj wkpqz zzptt", 5):
    print("FAIL: a query that matches nothing returns hits instead of an empty list"); bad = 1
sys.exit(bad)
PY
}
chk "all four retrievers answer through one interface with the reviewed flag; no match gives an empty list" retrievers_live
chk "decision record 005 has its five parts and links result files" decision_ok 005

section "Document intake (part of C12.g)"
manifest_check() {
  local f; f="$(ls knowledge/manifest.json src/teller/knowledge/manifest.json 2> /dev/null | head -1)"
  [ -n "$f" ] || { why "no knowledge manifest"; return 1; }
  jq -e '(if type == "array" then . elif (.documents | type) == "array" then .documents else [to_entries[] | .value] end) as $d
         | ([$d[] | select(.reviewed == true)] | length) >= 698
           and ([$d[] | select(([.. | strings | select(test("[0-9a-f]{64}"))] | length) == 0)] | length) == 0' \
    < "$f" > /dev/null 2>&1 || { why "$f doesn't list the 698 benchmark documents as reviewed, each with a content hash"; return 1; }
  has_target kb-add FILE=x || { why "no make kb-add"; return 1; }
}
chk "the manifest lists the 698 benchmark documents as reviewed with content hashes; make kb-add exists" manifest_check

# --------------------------------------------------------------------------------------------
section "The repo's stack: memory rules, citations, hosts"
chk "the repo's stack starts healthy" real_stack_up
pt_suite "query, retriever and intake tests" \
  tests/evals/test_queries.py::test_50_queries tests/evals/test_queries.py::test_every_query_agreed_by_checker \
  tests/evals/test_queries.py::test_split_15_and_35 tests/evals/test_queries.py::test_at_least_10_arabic_or_mixed \
  tests/evals/test_queries.py::test_check_file_has_no_answer_key \
  tests/knowledge/test_retrievers.py::test_same_interface_for_all_four tests/knowledge/test_retrievers.py::test_no_match_returns_empty \
  tests/knowledge/test_retrievers.py::test_hit_span_opens_the_passage tests/knowledge/test_retrievers.py::test_bm25_output_format_unchanged \
  tests/knowledge/test_retrievers.py::test_no_network_at_run_time \
  tests/knowledge/test_intake.py::test_698_start_reviewed tests/knowledge/test_intake.py::test_added_document_is_unreviewed_and_searchable \
  tests/knowledge/test_intake.py::test_duplicate_id_refused tests/knowledge/test_intake.py::test_review_adds_hash \
  tests/knowledge/test_intake.py::test_hits_carry_reviewed_flag
pt_suite "C6.c: memory is written only after verification; expired rows are never returned" \
  tests/memory/test_customer.py::test_no_write_before_verification tests/memory/test_customer.py::test_expired_row_not_returned \
  tests/memory/test_customer.py::test_expiry_boundary tests/memory/test_customer.py::test_forget_deletes_rows \
  tests/memory/test_lessons_store.py::test_lesson_expires_60_days_after_last_use tests/memory/test_lessons_store.py::test_lesson_source_must_be_improver
chk "the SQL isolation test exists" test -s tests/memory/test_rls.sql
pt_suite "C6.e: citations exist and were retrieved; no policy found means I don't know" \
  tests/evals/test_citations.py::test_reply_markers_match_citation_data tests/evals/test_citations.py::test_unknown_document_is_a_problem \
  tests/evals/test_citations.py::test_document_not_retrieved_is_a_problem tests/evals/test_citations.py::test_no_policy_found_says_dont_know
pt_suite "hosts search with the chosen retriever; the old traffic profile keeps BM25" \
  tests/hosts/test_tau_search.py::test_search_answered_by_host_not_benchmark tests/hosts/test_tau_search.py::test_old_profile_still_uses_bm25
chk "decision record 006 has its five parts and links result files" decision_ok 006
chk "make record-check replays one session per recording set with no miss" timeout 1200 make record-check
chk "docs/evidence/ci/M4.json: CI passed on an ancestor commit, confirmed with GitHub" ci_evidence M4

section "Checks and honest reporting"
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits
chk "no held-out case text in the repo (vault compared; counts only)" heldout_not_leaked

finish
