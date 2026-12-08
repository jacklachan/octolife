# OctoLife setup guide

Written so a person or an AI coding agent (Antigravity, Claude Code, Cursor) can follow it top to bottom.
**No API key is needed.** Everything runs locally. The models run through Ollama on your own machine.

Repo: https://github.com/jacklachan/octolife

## 0. What you need

- Python 3.11 or newer (`python --version`)
- Git
- Ollama, only for the real-model mode and the benchmark: https://ollama.com/download
- About 10 GB free disk if you want to re-run the full benchmark (4 models)

## 1. Get the code and install

```bash
git clone https://github.com/jacklachan/octolife.git
cd octolife
python -m venv .venv
```

Activate the virtual environment, then install:

| OS | Activate |
|---|---|
| Windows (PowerShell) | `.venv\Scripts\Activate.ps1` |
| Windows (Git Bash) | `source .venv/Scripts/activate` |
| macOS / Linux | `source .venv/bin/activate` |

```bash
pip install -e ".[dev]"
cp .env.example .env        # Windows PowerShell: Copy-Item .env.example .env
```

## 2. Check it works (no model needed)

```bash
python -m pytest
```

Expected: `49 passed`.

## 3. Use the assistant

The default `.env` uses `LLM_PROVIDER=mock`, which needs no model (keyword planner, rule-based answers).

```bash
python -m app.cli --seed     # once: loads the sample email, syllabus and job feed
python -m app.cli "what's due this month, any ML internships, and what's in my email?"
python -m app.cli            # interactive chat, type exit to quit
```

### With a real local model

```bash
ollama pull qwen2.5:7b       # 4.7 GB. Smaller: qwen2.5:1.5b (1 GB)
```

In `.env` set:

```
LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5:7b
```

Make sure Ollama is running (it starts automatically after install; otherwise run `ollama serve`), then use the same CLI commands as above.

### REST API (optional)

```bash
uvicorn app.main:app --app-dir backend --workers 1
```

Open http://127.0.0.1:8000/docs. Main endpoints: `POST /api/v1/ask` and `GET /api/v1/ask/{id}`.

## 4. Re-run the paper's benchmark (optional, about 2 hours on an 8 GB GPU)

```bash
ollama pull qwen2.5:0.5b
ollama pull qwen2.5:1.5b
ollama pull qwen2.5:7b
ollama pull llama3.2:3b
python eval/run.py --models qwen2.5:0.5b qwen2.5:1.5b qwen2.5:7b llama3.2:3b
python eval/tables.py                                         # LaTeX table rows
python eval/stats.py eval/results/exp12.jsonl eval/queries.json  # CIs, McNemar tests, lengths
```

Warning: `eval/run.py` overwrites `eval/results/exp12.jsonl` (the results used in the paper are committed in git, so `git checkout eval/results` restores them).
Keep the laptop plugged in and awake; sleep inflates latency numbers.
Details: `eval/README.md`.

## 5. Compile the paper

The paper is `paper/octolife.tex` with figures `paper/fig1_architecture.png` and `paper/fig2_sequence.png`.
On Overleaf: New Project > Upload Project, upload a zip of the `paper/` folder, then Recompile.

## Where things are

| Path | What |
|---|---|
| `backend/app/` | the app (agents, outbox, API, CLI) |
| `tests/` | 49 unit and integration tests |
| `eval/` | benchmark: data set, 57 queries, runner, results |
| `paper/` | LaTeX paper and figures |
| `docs/DETAILS.md` | how the system works, in plain words |

## Common problems

- `python` not found on Windows: use `py -3.11` instead of `python`.
- `LLMUnavailable` or connection refused: Ollama is not running, or the model in `.env` is not pulled (`ollama list`).
- Very slow answers: no GPU, so the model runs on CPU. Use `qwen2.5:1.5b` or keep `LLM_PROVIDER=mock`.
