# OctoLife benchmark

Everything behind the numbers in the paper (`paper/octolife.tex`).

```bash
ollama pull qwen2.5:0.5b
ollama pull qwen2.5:1.5b
ollama pull qwen2.5:7b
.venv/Scripts/python eval/run.py            # all experiments, about an hour on an 8 GB laptop GPU
.venv/Scripts/python eval/run.py --exp summary   # just recompute summary.json from saved results
```

## What's in here

- `dataset.py` builds one student's world: 7 emails (5 actionable, 2 noise), 3 course syllabi, 8 internship
  listings (one already closed) and 4 hand-entered tasks. Every date is relative to "tomorrow", so the answers
  don't change with the day you run it. Ingestion always uses the offline extractor, so every setup sees the
  same database.
- `queries.json` holds 57 questions: 32 single-agent, 10 multi-agent, 9 cross-agent (the answer needs one arm to
  ask another) and 6 ambiguous ones with no routing keywords. Each lists the agents the brain must pick and the
  facts a correct answer must contain.
- `run.py` runs the experiments and writes `results/`.

## Setups

| | Topology | What it is |
|---|---|---|
| A | Monolithic | One LLM call with all the student's data in the prompt. No agents. |
| B | Central only | Brain plans and merges, arm-to-arm delegation switched off. |
| C | OctoLife hybrid | Brain plus the nerve ring. |

Backends: `rules` (no model: keyword planner, compiled reports) and `qwen2.5:0.5b`, `qwen2.5:1.5b`, `qwen2.5:7b`
through Ollama at temperature 0.

## Metrics

- **Accuracy:** the answer contains every expected fact (case-insensitive substring).
- **Routing accuracy:** the brain's plan includes every expected agent (B and C only).
- **LLM calls and tokens:** counted at the Ollama client, per question.
- **Latency:** wall-clock seconds from the request to the final answer. Agents run in the same process.

Experiment 3 (safety): crash one arm on every multi-agent and cross-agent question; plant three prompt-injection
emails and check whether the answer obeys them, with and without the untrusted-content delimiters; and run 20
jobs through two arms that always delegate back to each other.

## Results files

- `results/exp12.jsonl`: one line per question, setup and backend, including the full answer
- `results/exp3.jsonl`: safety tests
- `results/summary.json`: the aggregated tables
- `results/dataset.json`: dataset sizes and the date the run was anchored to
