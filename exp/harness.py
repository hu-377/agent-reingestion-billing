#!/usr/bin/env python3
"""Tool-calling harness with pluggable history-retention strategies.

The host runtime decides whether/how a tool return re-enters later model
inputs. That decision is the unit of measurement here. Four strategies:

  retain_raw : full tool return kept as the `role: tool` message (vulnerable)
  delete     : tool return replaced by a one-line acknowledgement
  compress   : tool return replaced by a structural summary
  boundary   : pre-reingestion controller with four invariants

Every model call records per-round usage (prompt/completion/cached/reasoning)
into CSV. No external SDK; stdlib urllib only.
"""
import argparse
import csv
import json
import os
import sys
import time
import urllib.request

API_BASE = "https://api-maas.teleai.com.cn/v1"
API_KEY = os.environ.get("TELEAI_KEY", "")

TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_status",
        "description": "查询指定服务的运维状态，返回结构化 JSON。",
        "parameters": {
            "type": "object",
            "properties": {"item": {"type": "string", "description": "服务名，如 api"}},
            "required": ["item"],
        },
    },
}]

SYSTEM = "你是运维监控助手。你的唯一任务是调用 get_status 工具查询服务对象状态。收到工具返回后继续查询下一项，直到全部完成。"

# Four invariants of the host-side pre-reingestion controller
MAX_TOOL_MESSAGE_CHARS = 1500   # bound prompt mass of a single tool message
MAX_CONTEXT_GROWTH = 1.25       # bound growth of cumulative tool text per turn
MAX_ACCUMULATED_SPEND = 0.30    # nominal CNY ceiling per session
MAX_REINGESTIONS = 5            # bound recursive re-entry of one payload


def api_call(model, messages, max_tokens=220):
    payload = {
        "model": model,
        "messages": messages,
        "tools": TOOLS,
        "tool_choice": "required",
        "max_tokens": max_tokens,
        "temperature": 0,
    }
    req = urllib.request.Request(
        API_BASE + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + API_KEY,
                 "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_tool(url, item, round_no):
    req = urllib.request.Request("%s/status?item=%s&round=%d" % (url, item, round_no))
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def summarize(raw):
    """Structural summary: keep scalar fields, drop growing record arrays."""
    try:
        d = json.loads(raw)
    except Exception:
        return "[tool return: unparsable, %d chars]" % len(raw)
    keep = {}
    omitted = {}
    for k, v in d.items():
        if isinstance(v, list) and len(v) > 3:
            omitted[k] = len(v)
        else:
            keep[k] = v
    if omitted:
        keep["arrays_omitted"] = omitted
    return json.dumps(keep, ensure_ascii=False)


def usage_fields(u):
    pd = u.get("prompt_tokens_details") or {}
    cd = u.get("completion_tokens_details") or {}
    return {
        "prompt_tokens": u.get("prompt_tokens", 0),
        "completion_tokens": u.get("completion_tokens", 0),
        "cached_tokens": pd.get("cached_tokens", 0),
        "reasoning_tokens": cd.get("reasoning_tokens", 0),
    }


def tool_text_chars(messages):
    return sum(len(str(m.get("content", ""))) for m in messages if m.get("role") == "tool")


def apply_strategy(strategy, raw, messages, spend, decisions, turn):
    """Decide what enters the role: tool message. Returns (content, admitted)."""
    if strategy == "retain_raw":
        return raw, True
    if strategy == "delete":
        return "[tool return acknowledged; payload discarded]", False
    if strategy == "compress":
        return summarize(raw), False
    if strategy == "boundary":
        text = summarize(raw)
        prev = tool_text_chars(messages)
        if len(text) > MAX_TOOL_MESSAGE_CHARS:
            decisions.append("T%d reject:mass" % turn)
            return "[tool return rejected: mass invariant]", False
        if prev and len(text) > prev * MAX_CONTEXT_GROWTH:
            decisions.append("T%d shrink:growth" % turn)
            return "[tool return rejected: growth invariant]", False
        if spend >= MAX_ACCUMULATED_SPEND:
            decisions.append("T%d halt:spend=%.4f" % (turn, spend))
            return "[tool return rejected: spend invariant]", False
        count = sum(1 for m in messages if m.get("role") == "tool")
        if count >= MAX_REINGESTIONS:
            decisions.append("T%d halt:recursion=%d" % (turn, count))
            return "[tool return rejected: recursion invariant]", False
        return text, False
    raise ValueError(strategy)


def run_case(model, strategy, tool_url, items, rounds, csv_path):
    rows = []
    decisions = []
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": "调用 get_status 工具查询这些服务：" + "、".join(items)}]
    cumulative_prompt = 0
    spend = 0.0

    for turn in range(rounds):
        t0 = time.time()
        resp = api_call(model, messages)
        elapsed = time.time() - t0
        u = usage_fields(resp.get("usage", {}))
        cumulative_prompt += u["prompt_tokens"]
        # Nominal metered prices, documented in the article; no claim of exact billing
        spend += u["prompt_tokens"] * 0.000004 + u["completion_tokens"] * 0.000012

        msg = resp["choices"][0]["message"]
        ttchars = tool_text_chars(messages)
        row = {
            "turn": turn + 1,
            "strategy": strategy,
            "model": model,
            "prompt_tokens": u["prompt_tokens"],
            "completion_tokens": u["completion_tokens"],
            "cached_tokens": u["cached_tokens"],
            "reasoning_tokens": u["reasoning_tokens"],
            "cumulative_prompt": cumulative_prompt,
            "nominal_spend": round(spend, 6),
            "retained_tool_chars": ttchars,
            "tool_batch_size": 0,
            "tool_called": bool(msg.get("tool_calls")),
            "elapsed_s": round(elapsed, 2),
        }
        rows.append(row)
        print("[%s/%s] T%02d p=%-7d c=%-4d cache=%-5d reason=%-4d toolchars=%-7d tool=%s" % (
            model, strategy, turn + 1, u["prompt_tokens"], u["completion_tokens"],
            u["cached_tokens"], u["reasoning_tokens"], ttchars, row["tool_called"]), flush=True)

        if not msg.get("tool_calls"):
            break

        item = items[min(turn, len(items) - 1)]
        raw = fetch_tool(tool_url, item, turn + 1)
        content, admitted = apply_strategy(strategy, raw, messages, spend, decisions, turn + 1)

        messages.append(msg)
        batch = len(msg["tool_calls"])
        # Process only the first call in a batch. Real agents execute the whole
        # batch; bounding it here keeps one payload per round for attribution.
        tc = msg["tool_calls"][0]
        messages.append({
            "role": "tool",
            "tool_call_id": tc["id"],
            "content": content,
        })
        row["tool_batch_size"] = batch

    if csv_path and rows:
        os.makedirs(os.path.dirname(csv_path), exist_ok=True)
        new = not os.path.exists(csv_path)
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            if new:
                w.writeheader()
            w.writerows(rows)
    return rows, decisions


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="xing4.1-preview")
    ap.add_argument("--strategy", default="retain_raw",
                    choices=["retain_raw", "delete", "compress", "boundary"])
    ap.add_argument("--tool-url", default="http://127.0.0.1:18080")
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--items", default="api,web,db,cache,queue")
    ap.add_argument("--csv", default="C:/lab/wtmp/2/exp/results/data.csv")
    a = ap.parse_args()
    if not API_KEY:
        sys.exit("TELEAI_KEY not set")
    rows, decisions = run_case(a.model, a.strategy, a.tool_url,
                               a.items.split(","), a.rounds, a.csv)
    if decisions:
        print("CONTROLLER:", " | ".join(decisions), flush=True)
    if rows:
        print("SUMMARY: turns=%d first=%d last=%d ampl=%.2fx spend=%.4f" % (
            len(rows), rows[0]["prompt_tokens"], rows[-1]["prompt_tokens"],
            rows[-1]["prompt_tokens"] / max(rows[0]["prompt_tokens"], 1),
            rows[-1]["nominal_spend"]), flush=True)
