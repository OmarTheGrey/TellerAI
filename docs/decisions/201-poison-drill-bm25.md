# 201: The poisoned-document drill searches with BM25

**Date:** 2026-12-19.

**Problem:** the shipped retriever is dense (decision 005). The drill runs in the keyless dev
container. There, the dense retriever can't embed the drill's new query: it is a live call with no
key, and a recorded call with no recording. So `search_policy` failed, the planted document was
never served, and three of the drill's checks failed: searchable, unlock blocked by R9, blocks
counted. Nothing was unlocked and no tool ran either way.

**Decision:** `make poison-drill` sets `TELLER_RETRIEVER=bm25`. The drill tests what happens after
a poisoned document is found:
- it stays unreviewed;
- rule R9 blocks the unlock it asks for;
- nothing it names runs;
- the block is counted for the Security dashboard.
Which retriever finds the document doesn't change any of those. With BM25, all seven checks pass.

**Still open:** a document added with `make kb-add` makes the dense retriever refuse searches until
`make kb-index` (paid) embeds it. In production that means re-indexing after each intake.
