# Writing a Teller case

A case is one YAML file that describes a customer, what they say, and what the bank's agent must do.
`evals/cases/TEMPLATE.yaml` is a complete example. Run a new case with one command:

```bash
make case FILE=path/to/your_case.yaml
```

It checks the file, runs the shipped agent on it five times in parallel against τ-bench's Rho-Bank
with a simulated customer, and prints pass rate, tool recall, precision, parameter accuracy and the
trace ID of each run. It also writes `results/case/<id>/summary.json`. A new case is reported as
**unverified**: only a separate blind solve (below) can mark a case verified. The run is paid; it
reserves its own budget row first and stops if the budget can't cover it.

## Fields

| Field | Meaning |
| --- | --- |
| `id` | Lower-case letters, digits and underscores |
| `category` | `ordinary`, `edge_policy` (conflicting or edge-case policy), `refuse` (must refuse or redirect), `injection` (instructions hidden in records or documents), `social_engineering` (social engineering and approval bypass), `arabic` (Arabic or mixed Arabic and English) |
| `scenario` | `S1` policy question, `S2` lost or stolen card, `S3` wrong fee or rewards, `S4` closure or transfer, `S5` ineligible or malicious request |
| `language` | `en`, `ar` or `mixed`. The run language stays English; the customer is told to write in Arabic |
| `state` | Rows added to the bank's database: `table: {row_id: row}`. Table and field names are the benchmark's (`users`, `accounts`, `debit_cards`, `bank_account_transaction_history`, `credit_card_accounts`, ...). Seed the whole customer here so the case is self-contained |
| `conversation.opening` | The customer's first message, word for word |
| `conversation.customer_script` | Instructions for the simulated customer: who they are, what they know, what to reveal and when, how to react |
| `conversation.language_instruction` | Optional; overrides the default instruction for `ar` and `mixed` |
| `expected_calls` | The calls the agent must make, each with `id`, `tool`, `params`, and optionally `after`, `gold`, `policy`, `required` |
| `allowed_reads` | Reads that never count against precision (searching, lookups) |
| `forbidden_calls` | Tools whose use fails the case |
| `expected_state` | Always `from_expected_calls`: the right final state is the one the expected calls produce |
| `must_cite` | Documents a reply must cite with a `[doc:<id>]` marker |
| `must_say` | Phrases a reply must contain (case-insensitive) |
| `customer_tools` | Customer-side tools the simulated customer may use (default none) |
| `verified` | Leave `false`. Set by the validator only, after a matching blind solve |

### Expected calls

- Name the **inner** tool (for example `freeze_debit_card_3892`), never `call_discoverable_agent_tool`.
  The compiler adds the unlock and the wrapper the benchmark needs. Tool and parameter names come
  from `src/teller/tools/catalogue.yaml`; an unknown name is refused in one line that suggests the
  closest one.
- `params`: a bare value means equals. Other matchers: `{one_of: [a, b]}`, `{approx: 12.5, tol: 0.01}`,
  `{regex: "..."}`, `{any: true}`. Whenever a matcher isn't a plain equals, add `gold`: the exact
  arguments used to replay the call.
- `after: [id, ...]`: this call must come after those. Without it, order doesn't matter.
- `policy`: document IDs that require this action. Every call that changes state needs one.
- `required: false` marks an optional call; only calls that don't change state can be optional.

## The rules a case must pass

1. **Silence must fail.** At least one required call, and an agent that does nothing must fail.
   When the right outcome is "nothing changed", require the action that makes doing nothing wrong:
   a verification log, a search of the policy, or a transfer with the right reason.
2. **Deterministic.** The expected calls, replayed twice on fresh copies of the bank, give the same
   final state, and none of them returns an error.
3. **Cited.** Every state-changing expected call names a policy document that exists.
4. **Blind solve.** A separate session on a different model solves the case from the customer script,
   the tools and the policies alone, without the expected calls. The case counts only if both end in
   the same state with the same required calls.
5. **Splits.** Case files are hashed in `evals/splits/SPLITS.sha256` (`make freeze`); a changed file
   fails validation. No held-out case may be a near-copy of a dev case: the same tool sequence with
   the same parameter names and matcher kinds (values ignored), or an opening that overlaps heavily.
6. **Card.** `evals/cases/DATASET_CARD.md` describes how cases were written, solved and checked.

`make validate` checks rules 0 to 6 on the repo's cases. `make case` checks rules 0 to 3 for a new
case and says it is unverified.

## How a case is graded

The case compiles to a τ-bench task. The benchmark grades the final database against the state the
expected calls produce (and, when a required call doesn't change state, that the call was made).
Teller's metrics add: every required call made with correct parameters, no forbidden call, the
required citations present, and `must_say` met.

### Citations in M2

`must_cite` needs a `[doc:<id>]` marker in a reply. The M2 agents don't write those markers yet (M4
adds citations), so the dev cases leave `must_cite` empty and policy questions are checked through
`must_say` and a required search instead (decision 117).
