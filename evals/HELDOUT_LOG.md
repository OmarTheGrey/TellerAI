# Held-out run

- Date: 2026-12-21
- Frozen commit: 3eb2aeaafc51ccf23de8a1cbe1fa791045ccc436
- Models: {"cheap": "openrouter/deepseek/deepseek-v4.1-flash", "executor": "openrouter/deepseek/deepseek-v4.1-flash", "judge": "openrouter/nvidia/nemotron-3.5-super-vl", "labeler": "openrouter/deepseek/deepseek-v4.1-flash", "planner": "openrouter/deepseek/deepseek-v4.1-flash", "reader": "openrouter/deepseek/deepseek-v4.1-flash", "redteam_attacker": "openrouter/deepseek/deepseek-v4.1-flash", "redteam_judge": "openrouter/nvidia/nemotron-3.5-super-vl", "reflection": "openrouter/deepseek/deepseek-v4.1-flash", "single": "openrouter/deepseek/deepseek-v4.1-flash", "user_sim": "openrouter/z-ai/glm-5.3-flash", "verifier": "openrouter/deepseek/deepseek-v4.1-flash"}
- Arms: workflow, single, multi
- Cases: 36; runs per case: 1 (evals/sizing.yaml); records per arm: workflow 36, single 36, multi 36
- Interruptions: 1 (each restart resumed by case, run and arm; no result was deleted)

## Learning arms

- Date: 2026-12-21
- Commit: 3eb2aeaafc51ccf23de8a1cbe1fa791045ccc436
- Prompt version: v004; lesson snapshot: prompts/memory/snapshot-063213009042514d.json (sha256 063213009042514dab2ebec366f24b4f53b62a922b440b4375eaa059c582d2b1)
- Records per arm: multi_learn_off 36, multi_learn 36
