# 143: Citations as data, and citation checks that see the host's searches

**Context.** WP 4.6: every policy claim carries a document that exists and was retrieved in that
conversation, as a `[doc:<id>]` marker in the reply and as data. The hallucination metric's second
part (contracts section 10) counts citations of documents that don't exist or weren't retrieved;
`evals.metrics.retrieved_documents` found retrieved documents only in tool messages.

**Problem.** From M4 the benchmark host answers searches itself (decision 142), so a stored
benchmark transcript has no tool message for them. Left alone, every correct citation in an M4 run
would be counted as "not retrieved", which overstates hallucination.

**Decision.**

- `retrieved_documents` also reads `raw_data.teller_search[].doc_ids` on assistant messages, where
  the host records its searches. This keeps the metric's definition (documents a search returned in
  this conversation); it doesn't loosen it. Transcripts from before M4 have no `teller_search`, so
  their results are unchanged.
- The core's reply payload carries `citations` (document ID, the claim the marker ends, and the
  `start:end` span of the best-matching passage in that document) for markers a search in this
  conversation returned, and `citation_problems` for the rest. The reply text is never edited: a
  made-up citation stays in the transcript, where the checks count it, rather than being removed
  and hidden from the metric.
- `evals/citations.py` `check_citations(transcript)` reports `unknown_document`, `not_retrieved`,
  and `no_policy_found` (the searches before a reply all came back empty, yet it cites something or
  answers without saying it doesn't know, by the unanswerable classifier's phrase list). The
  judge's `supported` question runs only if a judge is passed; it isn't in use
  (`results/judge/kappa.json`).

**What would change it.** The judge's `supported` question coming into use (then `check_citations`
gets the judge by default); the web host (M9) storing transcripts in another shape.
