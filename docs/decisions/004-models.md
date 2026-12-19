# 004: Which models, for which role?

**Context:** the owner set the models: OpenRouter's DeepSeek V4.1 Flash, GLM 5.3 Flash and NVIDIA Nemotron Super VL (decision 101). The question is which model takes which role.

**Options:** each of the three models as the agent (strong) role; the same or a cheaper model for the reader, verifier and reranker (cheap) roles; GLM 5.3 Flash or Nemotron Super VL as the fallback.

**Evidence:** `results/models/summary.json` (claim `m5.models`). The shipped single agent on the 24 dev cases, live:

| Model as the agent | Pass rate | Tool recall | Tool precision | Cost per conversation | Latency |
| --- | --- | --- | --- | --- | --- |
| DeepSeek V4.1 Flash (2 runs a case, the ablation arm) | 0.63 | 0.72 | 0.83 | $0.0106 | 81 s |
| GLM 5.3 Flash (1 run a case) | 0.58 | 0.73 | 0.87 | $0.0071 | 77 s |
| Nemotron Super VL (1 run a case) | 0.54 | 0.79 | 0.84 | $0.0147 | 75 s |

With 1 or 2 runs a case (decision 196) the three pass rates sit inside each other's intervals.

**Decision:**
- DeepSeek V4.1 Flash keeps the agent roles (STRONG, CHEAP, REFLECTION): it has the highest pass rate measured.
- GLM 5.3 Flash stays the fallback and the simulated customer: it is the cheapest, and close on accuracy.
- Nemotron Super VL stays the judge. It is the most expensive as an agent, and a different model family keeps judging independent of the agent.

**What would change it:** a 5-runs rerun where GLM's pass rate is within DeepSeek's interval. GLM would then take the agent role, as about a third cheaper.
