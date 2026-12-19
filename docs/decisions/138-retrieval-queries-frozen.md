# 138: Retrieval queries agreed and frozen (M4 WP 4.1)

**Date:** 2026-12-19.

**Answering without the key:**
- `make query-check` wrote 56 queries (50 plus 6 spares) and copied the 698 policy documents.
- A separate `query-checker` agent session answered all 56 from the documents alone. It was dispatched by the orchestrator and saw no answer key.
- It flagged four queries whose only matching documents give the key figure as "[value not available]": q13, q28, q29 and q43.
- It left out `doc_checking_accounts_checking_accounts_(general)_009` for q46 on purpose: that document is an agent instruction rather than an answer.

**Agreement:** `make query-agree` kept the queries where the key and the checker agree. 50 agreed, the number needed, with none short. The 15 tuning and 35 test split was written to `evals/retrieval/split.csv`.

**Freeze:** `make freeze` added the split to `evals/splits/SPLITS.sha256`. That's why this record is in the same commit.
