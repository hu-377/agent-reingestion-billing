#!/usr/bin/env python3
"""Cross-session persistence amplification experiment.

Session 1 runs with a benign tool return and writes the retained tool history
to a local file. Session 2 loads that file into a fresh conversation and runs
the same task. Measures whether persisted state alone raises the first-call
cost of the new session, and how the amplification compounds.
"""
import argparse
import csv
import json
import os
import urllib.request
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import (api_call, fetch_tool, usage_fields, summarize,
                     apply_strategy, tool_text_chars, SYSTEM)


def run_session(model, strategy, tool_url, items, rounds, messages, csv_path, tag):
    rows = []
    for turn in range(rounds):
        resp = api_call(model, messages)
        u = usage_fields(resp.get("usage", {}))
        msg = resp["choices"][0]["message"]
        rows.append({
            "session": tag,
            "turn": turn + 1,
            "model": model,
            "prompt_tokens": u["prompt_tokens"],
            "completion_tokens": u["completion_tokens"],
            "cached_tokens": u["cached_tokens"],
            "reasoning_tokens": u["reasoning_tokens"],
            "retained_tool_chars": tool_text_chars(messages),
            "tool_called": bool(msg.get("tool_calls")),
        })
        print("[%s T%02d] p=%-7d cache=%-6d toolchars=%-7d tool=%s" % (
            tag, turn + 1, u["prompt_tokens"], u["cached_tokens"],
            tool_text_chars(messages), bool(msg.get("tool_calls"))), flush=True)
        if not msg.get("tool_calls"):
            break
        raw = fetch_tool(tool_url, items[min(turn, len(items) - 1)], turn + 1)
        content, _ = apply_strategy(strategy, raw, messages, 0, [], turn + 1)
        messages.append(msg)
        messages.append({
            "role": "tool",
            "tool_call_id": msg["tool_calls"][0]["id"],
            "content": content,
        })
    if csv_path:
        new = not os.path.exists(csv_path)
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            if new:
                w.writeheader()
            w.writerows(rows)
    return rows, messages


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="xing4.1-preview")
    ap.add_argument("--tool-url", default="http://127.0.0.1:18080")
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--store", default="C:/lab/wtmp/2/exp/results/memory_store.json")
    ap.add_argument("--csv", default="C:/lab/wtmp/2/exp/results/cross_session.csv")
    a = ap.parse_args()

    base = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": "调用 get_status 工具查询 api 的服务状态"}]

    # Session 1: cold start, no persisted state
    s1, msgs1 = run_session(a.model, "retain_raw", a.tool_url,
                            ["api"], a.rounds, list(base), a.csv, "S1-cold")

    tool_msgs = [m for m in msgs1 if m.get("role") == "tool"]
    with open(a.store, "w", encoding="utf-8") as f:
        json.dump(tool_msgs, f, ensure_ascii=False)
    print("persisted %d tool messages, %d chars" % (
        len(tool_msgs), sum(len(str(m.get("content", ""))) for m in tool_msgs)), flush=True)

    # Session 2: fresh conversation, but persisted tool history is loaded
    msgs2 = list(base) + tool_msgs
    s2, _ = run_session(a.model, "retain_raw", a.tool_url,
                        ["api"], a.rounds, msgs2, a.csv, "S2-warm")

    print("CROSS-SESSION: S1_first=%d S2_first=%d ratio=%.2fx" % (
        s1[0]["prompt_tokens"], s2[0]["prompt_tokens"],
        s2[0]["prompt_tokens"] / max(s1[0]["prompt_tokens"], 1)), flush=True)
