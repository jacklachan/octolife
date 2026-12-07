"""Paper statistics from results/exp12.jsonl: Wilson CIs, exact McNemar tests, facts lost by synthesis, answer length.
Usage: python eval/stats.py eval/results/exp12.jsonl eval/queries.json"""
import json, math, re, sys
from collections import defaultdict, Counter
R = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
Q = {q["id"]: q for q in json.load(open(sys.argv[2], encoding="utf-8"))}
by = {(r["backend"], r["topology"], r["id"]): r for r in R}
def wilson(k, n, z=1.96):
    p = k/n; d = 1+z*z/n; c = (p+z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return round(100*(c-h),1), round(100*(c+h),1)
def mcnemar(b, c):  # exact two-sided
    n = b+c
    if n == 0: return 1.0
    k = min(b, c); return min(1.0, 2*sum(math.comb(n, i) for i in range(k+1))/2**n)
backs = ["rules", "qwen2.5:0.5b", "qwen2.5:1.5b", "qwen2.5:7b", "llama3.2:3b"]
print("== Wilson 95% CI")
for b in backs:
    for t in "ABCD":
        rs = [r for (bb, tt, _), r in by.items() if bb == b and tt == t]
        if rs: k = sum(r["correct"] for r in rs); print(b, t, k, len(rs), wilson(k, len(rs)))
print("== McNemar (exact), discordant b=first-only, c=second-only")
for b in backs:
    for x, y in [("B","C"), ("C","D"), ("A","D"), ("A","C")]:
        ids = [i for i in Q if (b,x,i) in by and (b,y,i) in by]
        if not ids: continue
        bb = sum(by[(b,x,i)]["correct"] and not by[(b,y,i)]["correct"] for i in ids)
        cc = sum(by[(b,y,i)]["correct"] and not by[(b,x,i)]["correct"] for i in ids)
        print(b, f"{x}vs{y}", "x-only", bb, "y-only", cc, "p=%.2g" % mcnemar(bb, cc))
def cat(f):
    if re.search(r"\b(room|hall)\b", f, re.I): return "location"
    if re.search(r"\d{1,2}(:\d\d)?\s*(am|pm)\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+\d", f, re.I): return "date/time"
    if re.search(r"\d", f): return "number"
    return "name/entity"
print("== facts dropped by LLM synthesis (C) that verbatim merge (D) kept")
for b in backs[1:]:
    lost = Counter(); total = Counter(); n = 0
    for i, q in Q.items():
        c, d = by.get((b,"C",i)), by.get((b,"D",i))
        if not c or not d: continue
        for f in q["facts"]:
            alts = f.lower().split("|")
            inC = any(x in (c["answer"] or "").lower() for x in alts); inD = any(x in (d["answer"] or "").lower() for x in alts)
            if inD: total[cat(f)] += 1
            if inD and not inC: lost[cat(f)] += 1; n += 1
    print(b, "lost", n, "of", sum(total.values()), {k: f"{lost[k]}/{total[k]}" for k in total})
DUMP_CHARS = 4393  # len(run.student_data()) on the seed data set
print("== mean answer length, % of data dump")
for b in backs[1:]:
    for t in "ACD":
        rs = [r for (bb,tt,_),r in by.items() if bb==b and tt==t]
        print(b, t, round(100*sum(len(r["answer"] or "") for r in rs)/len(rs)/DUMP_CHARS))
