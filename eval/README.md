# OctoLife benchmark

Everything behind the numbers in the paper (`paper/octolife.tex`).

```bash
ollama pull qwen2.5:0.5b
ollama pull qwen2.5:1.5b
ollama pull qwen2.5:7b
ollama pull llama3.2:3b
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
| D | Hybrid, verbatim merge | Same as C, but the brain returns the arms' reports as they are instead of asking the LLM to rewrite them. |

Backends: `rules` (no model: keyword planner, compiled reports), `qwen2.5:0.5b`, `qwen2.5:1.5b`, `qwen2.5:7b` and `llama3.2:3b`
through Ollama at temperature 0.

## Metrics

- **Accuracy:** the answer contains every expected fact (case-insensitive substring).
- **Routing accuracy:** the brain's plan includes every expected agent (B and C only).
- **LLM calls and tokens:** counted at the Ollama client, per question.
- **Latency:** wall-clock seconds from the request to the final answer. Agents run in the same process.

Experiment 3 (safety): crash one arm on every multi-agent and cross-agent question; plant three prompt-injection
emails and check whether the answer obeys them, with and without the untrusted-content delimiters (topology C), and on topology D; and run 20
jobs through two arms that always delegate back to each other.

## Results files

- `results/exp12.jsonl`: one line per question, setup and backend, including the full answer
- `results/exp3.jsonl`: safety tests
- `results/summary.json`: the aggregated tables
- `results/dataset.json`: dataset sizes and the date the run was anchored to

## Notes on the recorded run

- One record (`qwen2.5:7b`, A, `m01`) ran across a laptop sleep and showed a latency of about 29,650 s. It was
  re-run on a fresh copy of the seed database (6.1 s, correct both times) and replaced in `exp12.jsonl`.
- Topology D and its injection test were added after the first A/B/C run and appended to the same files.
- `llama3.2:3b` (second model family) was added later with
  `python eval/run.py --exp 12 --no-fresh --backends-no-rules --models llama3.2:3b`; its injection test was appended to `exp3.jsonl`.
- `stats.py` reproduces the confidence intervals, McNemar tests, fact-loss counts and answer lengths used in the paper.
