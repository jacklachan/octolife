"""Print the paper's result tables as LaTeX rows, straight from results/summary.json (no hand-copying)."""
import json
from pathlib import Path

S = json.loads((Path(__file__).parent / "results" / "summary.json").read_text(encoding="utf-8"))
NAMES = {"A": "A: Monolithic", "B": "B: Central only", "C": "C: OctoLife hybrid", "D": "D: Hybrid, verbatim merge"}
MODELS = {"rules": "No LLM (rules)", "qwen2.5:0.5b": "qwen2.5:0.5b", "qwen2.5:1.5b": "qwen2.5:1.5b",
          "qwen2.5:7b": "qwen2.5:7b"}
ORDER = list(MODELS)


def f(x, nd=1):
    return "--" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


rows = sorted(S["exp12"], key=lambda r: (ORDER.index(r["backend"]), r["topology"]))
print("% Table: topology x backend")
for r in rows:
    print(f"{MODELS[r['backend']]} & {r['topology']} & {f(r['acc'])} & {f(r['acc_cross'])} & {f(r['routing'])} & "
          f"{f(r['calls'], 2)} & {r['tokens']} & {f(r['lat_mean'], 2)} \\\\")
print("\n% Table: accuracy by query type")
for r in rows:
    print(f"{MODELS[r['backend']]} & {r['topology']} & {f(r['acc_single'])} & {f(r['acc_multi'])} & "
          f"{f(r['acc_cross'])} & {f(r['acc_ambiguous'])} \\\\")
print("\n% Table: backend reliability (topology C)")
for r in (r for r in rows if r["topology"] in ("C", "D")):
    print(f"{MODELS[r['backend']]} & {r['topology']} & {f(r['routing'])} & {f(r['routing_exact'])} & "
          f"{f(r['agents_per_plan'], 2)} & {f(r['llm_plan'])} & {f(r['synth_fallback'])} & "
          f"{f(r['acc'])} & {f(r['lat_mean'], 2)} & {f(r['lat_median'], 2)} \\\\")
if "exp3" in S:
    print("\n% exp3")
    print(json.dumps(S["exp3"], indent=1))
