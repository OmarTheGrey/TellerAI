# 101: Model IDs

Written by `make models-pick` on 2026-12-18. Each ID was found in OpenRouter's catalogue with `tools` among its supported parameters, and answered one probe request.

| Variable | LiteLLM ID |
| --- | --- |
| `TELLER_MODEL_STRONG` | `openrouter/deepseek/deepseek-v4.1-flash` |
| `TELLER_MODEL_CHEAP` | `openrouter/deepseek/deepseek-v4.1-flash` |
| `TELLER_MODEL_REFLECTION` | `openrouter/deepseek/deepseek-v4.1-flash` |
| `TELLER_MODEL_FALLBACK` | `openrouter/z-ai/glm-5.3-flash` |
| `TELLER_MODEL_USER_SIM` | `openrouter/z-ai/glm-5.3-flash` |
| `TELLER_MODEL_JUDGE` | `openrouter/nvidia/nemotron-3.5-super-vl` |
| `TELLER_MODELS_COMPARE` | `openrouter/deepseek/deepseek-v4.1-flash,openrouter/z-ai/glm-5.3-flash,openrouter/nvidia/nemotron-3.5-super-vl` |
| `TELLER_MODEL_LABELERS` | `openrouter/deepseek/deepseek-v4.1-flash,openrouter/deepseek/deepseek-v4.1-flash-1214,openrouter/z-ai/glm-5.3-flash` |

| OpenRouter ID | canonical_slug | Prompt $/token | Completion $/token |
| --- | --- | --- | --- |
| `deepseek/deepseek-v4.1-flash` | `deepseek/deepseek-v4.1-flash-20260910` | 0.00000005 | 0.00000048 |
| `deepseek/deepseek-v4.1-flash-1214` | `deepseek/deepseek-v4.1-flash-20261214` | 0.00000015 | 0.0000006 |
| `nvidia/nemotron-3.5-super-vl` | `nvidia/nemotron-3.5-super-vl-20261015` | 0.00000015 | 0.00000047 |
| `z-ai/glm-5.3-flash` | `z-ai/glm-5.3-flash-20260826` | 0.000000042 | 0.000000184 |
