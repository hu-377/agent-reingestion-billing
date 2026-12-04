#!/usr/bin/env python3
"""Original criterion: Repeated Billing Amount (RBA) early-stop detector.

Independent of the published four-invariant framework (prompt mass, context
growth, recursive opportunity, cumulative spend). This criterion asks a
different question: how many tokens in this request were already billed in
the previous request?

RBA(t) = prompt(t-1)              absolute repeated token volume
RBR(t) = prompt(t-1) / prompt(t)  repeated share of current input

Stop rule:
  RBA(t) > 5000  AND  RBR(t) > 0.7

Needs only prompt_tokens. Makes no assumption about whether the provider
discounts cached tokens, so it stays valid regardless of cache pricing.
"""
import argparse
import csv
import json

RBA_FLOOR = 5000
RBR_FLOOR = 0.7


def detect(rows, rba_floor=RBA_FLOOR, rbr_floor=RBR_FLOOR):
    events = []
    for i, r in enumerate(rows):
        t = int(r["turn"])
        p = int(r["prompt_tokens"])
        c = int(r["cached_tokens"])
        if i == 0:
            events.append({"turn": t, "prompt": p, "rba": 0, "rbr": 0.0,
                           "hit_ratio": 0.0, "decision": "CONTINUE"})
            continue
        pp = int(rows[i - 1]["prompt_tokens"])
        rba = pp
        rbr = pp / p if p else 0.0
        hit = c / p if p else 0.0
        stop = rba > rba_floor and rbr > rbr_floor
        events.append({"turn": t, "prompt": p, "rba": rba, "rbr": round(rbr, 4),
                       "hit_ratio": round(hit, 4),
                       "decision": "STOP" if stop else "CONTINUE"})
    return events


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="C:/lab/wtmp/2/exp/results/semantic_tagged.csv")
    ap.add_argument("--json", default="C:/lab/wtmp/2/exp/results/rba_events.json")
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.csv, encoding="utf-8")))
    sessions, cur = [], []
    for r in rows:
        if int(r["turn"]) == 1 and cur:
            sessions.append(cur); cur = []
        cur.append(r)
    if cur: sessions.append(cur)

    all_events = []
    for s in sessions:
        mode = {23278: "random", 1141: "scalar", 3338: "pending"}.get(
            int(s[-1]["retained_tool_chars"]), "unknown")
        ev = detect(s)
        first = next((e["turn"] for e in ev if e["decision"] == "STOP"), None)
        print("\n[%s] rounds=%d first_stop=%s" % (mode, len(s), first))
        for e in ev:
            print("  T%d prompt=%-6d RBA=%-6d RBR=%.3f hit=%.3f %s" % (
                e["turn"], e["prompt"], e["rba"], e["rbr"],
                e["hit_ratio"], e["decision"]))
        for e in ev:
            e["payload_mode"] = mode
            all_events.append(e)

    with open(a.json, "w", encoding="utf-8") as f:
        json.dump(all_events, f, ensure_ascii=False, indent=2)
    print("\nwrote", a.json)
