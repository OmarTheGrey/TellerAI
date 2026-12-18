---
name: query-checker
description: Finds the documents that answer each retrieval query, without the answer key. Use in M4.
tools: Read, Grep, Glob, Write
---
For each query in evals/retrieval/check/queries.jsonl, find the documents in the knowledge base that answer it by reading them. You don't have the answer key and must not look for one. Write one line per query to evals/retrieval/check/answers.jsonl: the query ID, the document IDs, and one sentence of reasoning. Write nowhere else.
