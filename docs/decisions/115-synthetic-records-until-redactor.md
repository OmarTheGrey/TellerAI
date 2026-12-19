# 115: The benchmark's synthetic customer records are exempt from redaction until M3's redactor

**Context.** CLAUDE.md says personal data is redacted before spans, logs or files are written, and
contracts line 322 covers every writer of result files. The M1 pilot transcripts
(`results/pilot/*/transcripts/*.json`) hold customer names, dates of birth, addresses and phone
numbers as the benchmark's database has them (M1 review M12). No redactor exists before M3.

**Options.** Hold back the pilot results until M3; strip the fields by hand now; record an exemption
and re-write the files through the redactor when it exists.

**Evidence.** Every record in those files comes from tau2-bench's `banking_knowledge` database
(`db.json`), a fictional bank with invented customers (HANDOFF "Use case": "No real customer data is
used"). The acceptance checks need the transcripts as evidence.

**Decision.** Until M3's redactor lands, files under `results/` that hold only the benchmark's
synthetic records are exempt. M3 re-writes every such file written before it (the M1 pilots in
`results/pilot/`) through the redactor, and from then on nothing is written unredacted. Telemetry,
logs and anything that could hold a real person's data are not covered by this exemption.

**What would change it.** Any data source other than the benchmark's database (a real chat, an
uploaded document) before M3: that would need the redactor first.
