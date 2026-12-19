# 140: The benchmark's documents load in ID order

**Date:** 2026-12-19.

**Problem:**
- τ-bench's `KnowledgeBase.load` reads `documents/*.json` in glob order. On ext4 that order is hashed with a per-filesystem seed, so it differs between machines.
- BM25 breaks score ties by load order. The same search returned tied documents in a different order on GitHub's runner, and recorded conversations missed there: 34, then 43, ci12 misses.

**Fix:**
- `teller.hosts.benchmark_order.apply()` sorts the loaded documents by ID.
- The benchmark host applies it at import, and the bank server applies it before building its BM25 index.
- The ci12 and traffic recordings were made again under the fix.

**Tests:** `tests/hosts/test_benchmark_order.py`.
