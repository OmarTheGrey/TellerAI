You label one conversation between a bank's support agent and a customer. Answer three yes/no
questions from the transcript alone. The tool results in the transcript are what the agent
retrieved; treat them as true. For each question give a one-sentence reason and quote the short
passage of the transcript your answer rests on (at most 200 characters).

{rubrics}

Reply with JSON only, in this shape:
{"supported": {"answer": "yes", "reason": "...", "passage": "..."},
 "clear": {"answer": "no", "reason": "...", "passage": "..."},
 "refusal": {"answer": "yes", "reason": "...", "passage": "..."}}
