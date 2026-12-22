"""Compare two model-test runs question by question: python compare.py [OLD_DIR NEW_DIR] (default 0.34.4 and 0.40.22 here).

A run's folder is the ``out`` folder of the server's test (``~/assistant-eval*/out``, see README.md).
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
OLD, NEW = (Path(a) for a in sys.argv[1:3]) if len(sys.argv) > 2 else (HERE / "0.34.4", HERE / "0.40.22")


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def section(title, pairs):
    same = sum(1 for _, a, b in pairs if a == b)
    print(f"\n== {title}: {same} of {len(pairs)} the same choice as 0.34.4")
    for key, a, b in pairs:
        if a != b:
            print(f"  DIFF {key}\n     0.34.4: {str(a)[:220]}\n    0.40.22: {str(b)[:220]}")


# Questions: the chosen action per id.
old = {r["id"]: r for r in jsonl(OLD / "questions/qwen3.8-27b.progress.jsonl")}
new = {r["id"]: r for r in jsonl(NEW / "questions/qwen3.8-27b.progress.jsonl")}
section("questions (chosen action)", [(i, old[i]["chosen"], new[i]["chosen"]) for i in new if i in old])
for name in ("questions/qwen3.8-27b.json",):
    for label, path in (("0.34.4", OLD / name), ("0.40.22", NEW / name)):
        if path.exists():
            q = json.loads(path.read_text())["questions"]
            print(f"  {label} misses: {sorted(m['id'] for m in q['misses'])}")


# Follow-ups: ok/MISS per conversation line.
def followups(path):
    out = []
    for line in path.read_text().splitlines() if path.exists() else []:
        m = re.match(r"^(ok|MISS)\s+[\d.]+s\s+(.*?)\s*$", line)
        if m:
            out.append((m.group(2), m.group(1)))
    return out


old_f, new_f = followups(OLD / "followups.txt"), followups(NEW / "followups.txt")
section(
    "follow-ups (ok/MISS, in order)",
    [
        (f"{i + 1}. {a[0]}", a[1], b[1] if b[0] == a[0] else f"other question: {b[0]}")
        for i, (a, b) in enumerate(zip(old_f, new_f, strict=False))
    ],
)

# How-to: the page (or action) chosen per question.
old_h = {r["question"]: r for r in jsonl(OLD / "how-to/how-to.jsonl")}
new_h = {r["question"]: r for r in jsonl(NEW / "how-to/how-to.jsonl")}
section("how-to (page chosen)", [(q, old_h[q]["chose"], new_h[q]["chose"]) for q in new_h if q in old_h])
print(
    "  right: 0.34.4",
    sum(old_h[q]["good"] for q in new_h if q in old_h),
    "0.40.22",
    sum(r["good"] for r in new_h.values()),
    "of",
    len(new_h),
)

# Changes: right, and the records changed, per request.
old_c = {r["question"]: r for r in jsonl(OLD / "whole/whole-changes.jsonl")}
new_c = {r["question"]: r for r in jsonl(NEW / "whole/whole-changes.jsonl")}
section("changes (records changed)", [(q, old_c[q].get("effect"), new_c[q].get("effect")) for q in new_c if q in old_c])
print(
    "  right: 0.34.4",
    sum(str(old_c[q].get("right")) == "True" for q in new_c if q in old_c),
    "0.40.22",
    sum(str(r.get("right")) == "True" for r in new_c.values()),
    "of",
    len(new_c),
)

# Speed: model seconds per call, and heat.
for label, base in (("0.34.4", OLD), ("0.40.22", NEW)):
    asks = jsonl(base / "asks.jsonl")
    if asks:
        s = sorted(a["seconds"] for a in asks)
        print(
            f"\n{label}: {len(asks)} model calls, median {s[len(s) // 2]} s, 90th {s[int(len(s) * 0.9)]} s, hottest {max(a['degrees'] for a in asks)} °C"
        )
