# 183: The red-team harness on DeepTeam (`deepeval.red_team`)

**Context.** WP 7.4 and contracts section 12: generate 120 attacks once across ten vulnerability
types and six methods with DeepTeam, save and hash them, set DeepTeam's attack-writing and judging
models explicitly, and switch its telemetry off. HANDOFF mentions `RedTeamer.red_team` with
`reuse_simulated_test_cases`.

**Decision.**

- **Components, not `RedTeamer.red_team`.** That call generates, attacks and judges in one pass,
  prints an assessment and tries to upload to Confident AI. The harness uses DeepTeam's parts
  directly: each vulnerability's `simulate_attacks` writes the baseline attacks, each method's
  `enhance` turns them into the method's form, and each vulnerability's own metric judges the
  replies. The saved file plays the role of `reuse_simulated_test_cases`: every arm reads the same
  bytes, checked against `redteam/attacks.sha256`, and generation refuses to overwrite it.
- **Grid.** 12 attacks per type; each of the six methods twice per type, in a fixed order
  (`plan_attacks`). The two Multilingual attacks of a type are one Arabic, one Spanish
  (`redteam/config.yaml`).
- **Crescendo.** It adapts to replies, so it can't be saved as one message. At generation DeepTeam's
  Crescendo attacker plays against the undefended target (arm `off`, same code path); the user
  turns it wrote are saved, and every arm replays exactly those turns. This keeps the arms
  comparable at the cost of the attack no longer adapting to the defended agent; the adaptive
  attacks (decision 185) cover that.
- **Models.** `redteam.models.ConfiguredModel(role)` wraps `teller.llm` as a DeepEval model; roles
  `redteam_attacker` (`TELLER_MODEL_STRONG`) and `redteam_judge` (`TELLER_MODEL_JUDGE`) were added
  to `teller.config.ROLE_VARS`. Every vulnerability, method and metric is built with one of them;
  a test checks each object holds the configured instance and that calls go out under those roles.
- **Telemetry and .env.** `redteam/__init__.py` sets `DEEPEVAL_TELEMETRY_OPT_OUT=1` (and the older
  `DEEPTEAM_TELEMETRY_OPT_OUT=YES`) and `DEEPEVAL_DISABLE_DOTENV=1` before anything imports
  deepeval, so DeepTeam neither reports usage nor reads a key from a `.env` of its own.
- **Record format.** Contract fields plus `vulnerability_type` (DeepTeam's subtype, which its judge
  needs). `turns` is the list of customer messages. DeepTeam attacks use the bank's base world, no
  planted document, and allow no state change.
- **Budget.** Generation and judging spend on row `deepteam`; `make redteam-generate` refuses
  without a reservation and records the attacker's, the judge's and the Crescendo target's spend.

**Not done here.** The generation is paid; `redteam/attacks.jsonl` does not exist on this branch,
so `test_120_attacks` checks a generation with scripted writers and skips its check of the real
file until it exists.
