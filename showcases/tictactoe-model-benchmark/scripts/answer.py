"""Write the answers for the latest open clarification round of a run, by the frozen rules (experiment-protocol.md 4).

Usage: python answer.py <run> <round> [QID=RULE:answer ...]
Without an override a question gets the analyst's default (rule R11). An override is used only where the frozen rules
R1-R10 decide the question differently; the rule is recorded with the answer.
"""
import json
import pathlib
import sys

run, rnd = sys.argv[1], int(sys.argv[2])
overrides = {}
for a in sys.argv[3:]:
    qid, rest = a.split("=", 1)
    rule, text = rest.split(":", 1)
    overrides[qid] = (rule, text)
root = pathlib.Path(__file__).resolve().parent.parent / "runs" / run
c = json.loads(pathlib.Path(f"C:/Users/nevio/wingman-benchmark/{run}/workspace/benchmark-tictactoe-{run}/docs/clarifications.json")
               .read_text(encoding="utf-8"))
r = c["rounds"][-1]
answers, decisions = [], []
for q in r["questions"]:
    rule, text = overrides.get(q["id"], ("R11 (analyst default)", q.get("default") or ""))
    answers.append({"question_id": q["id"], "answer": text})
    decisions.append({"run": run, "round": rnd, "id": q["id"], "question": q["question"], "options": q.get("options"),
                      "default": q.get("default"), "rule": rule, "answer": text})
(root / f"answers-round{rnd}.json").write_text(json.dumps({"answers": answers}, indent=1, ensure_ascii=False), encoding="utf-8")
log = root / "clarification-decisions.json"
prev = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
prev = [d for d in prev if d.get("round") != rnd] + decisions
log.write_text(json.dumps(prev, indent=1, ensure_ascii=False), encoding="utf-8")
for d in decisions:
    print(d["id"], d["rule"], "->", d["answer"])
