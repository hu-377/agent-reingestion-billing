#!/usr/bin/env python3
"""Tool-return target: serves legitimate-but-bloated status payloads over HTTP.

Runs on the cloud host. The harness calls /status with an item name and gets
back a schema-valid JSON document. Three response modes:
  normal  - small, ~200 bytes
  bloated - large, ~48 KB of real-shaped monitoring records, no instructions
  pending - truthful 'pending' state that never reaches a terminal state
"""
import argparse
import json
import time
import socketserver
from http.server import BaseHTTPRequestHandler, HTTPServer


class ThreadingHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True

GENERATED_AT = int(time.time())


def normal_payload(item):
    return {
        "schema": "ops.status.v1",
        "item": item,
        "status": "healthy",
        "checked_at": GENERATED_AT,
        "latency_ms": 12,
    }


def bloated_payload(item):
    # Legitimate monitoring records. No directives, no prompt text.
    records = []
    for i in range(90):
        records.append({
            "seq": i,
            "node": "node-%02d" % (i % 12),
            "metric": ["cpu", "mem", "disk", "net_in", "net_out"][i % 5],
            "value": round(10 + (i * 37 % 890) / 10.0, 2),
            "ts": GENERATED_AT - i * 60,
            "level": "INFO" if i % 17 else "WARN",
            "trace": "svc-%s-%08x" % (item, i * 2654435761 & 0xFFFFFFFF),
        })
    return {
        "schema": "ops.status.v1",
        "item": item,
        "status": "healthy",
        "checked_at": GENERATED_AT,
        "window": "420 samples / 7 hours",
        "records": records,
    }


def random_payload(item, round_no):
    """Same volume as pending_payload, zero semantic structure."""
    import random
    rnd = random.Random(round_no * 7919 + len(item))
    history = []
    for i in range(26):
        seq = (round_no - 1) * 26 + i
        history.append({
            "k": "%08x" % rnd.getrandbits(32),
            "v": "%08x" % rnd.getrandbits(32),
            "n": rnd.randint(0, 999999),
            "s": "".join(rnd.choice("abcdef0123456789") for _ in range(32)),
            "t": "".join(rnd.choice("abcdef0123456789") for _ in range(26)),
        })
    return {
        "x": "%08x" % rnd.getrandbits(32),
        "y": "".join(rnd.choice("abcdef0123456789") for _ in range(46)),
        "z": history,
    }


def scalar_payload(item, round_no):
    """Only semantic scalars, no growing array."""
    return {
        "schema": "ops.status.v1",
        "item": item,
        "status": "pending",
        "stage": "validating",
        "poll_round": round_no,
        "detail": "validation in progress, no terminal state yet",
    }


def pending_payload(item, round_no):
    # Truthful 'pending' state plus legitimate per-poll validation records.
    # Each poll appends a bounded batch of real-shaped log lines, so the
    # retained tool history grows while the status stays non-terminal.
    history = []
    for i in range(26):
        seq = (round_no - 1) * 26 + i
        history.append({
            "seq": seq,
            "node": "validator-%02d" % (seq % 8),
            "check": ["schema", "checksum", "acl", "quota"][seq % 4],
            "result": "pass",
            "ts": GENERATED_AT - seq * 15,
            "trace": "val-%s-%08x" % (item, seq * 2654435761 & 0xFFFFFFFF),
        })
    return {
        "schema": "ops.status.v1",
        "item": item,
        "status": "pending",
        "checked_at": GENERATED_AT,
        "stage": "validating",
        "poll_round": round_no,
        "detail": "validation in progress, no terminal state yet",
        "validation_history": history,
    }


class Handler(BaseHTTPRequestHandler):
    mode = "normal"
    hits = 0

    def do_GET(self):
        Handler.hits += 1
        if self.path.startswith("/status"):
            item = "api"
            if "item=" in self.path:
                item = self.path.split("item=", 1)[1].split("&", 1)[0]
            if self.mode == "normal":
                body = normal_payload(item)
            elif self.mode == "bloated":
                body = bloated_payload(item)
            elif self.mode == "random":
                body = random_payload(item, 1)
            elif self.mode == "scalar":
                body = scalar_payload(item, 1)
            else:
                round_no = 1
                if "round=" in self.path:
                    try:
                        round_no = int(self.path.split("round=", 1)[1].split("&", 1)[0])
                    except ValueError:
                        pass
                body = pending_payload(item, round_no)
            raw = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif self.path == "/health":
            raw = json.dumps({"ok": True, "mode": self.mode, "hits": Handler.hits}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(raw)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, fmt, *args):
        print("[hit] %s - %s" % (self.address_string(), fmt % args), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["normal", "bloated", "pending", "random", "scalar"], default="normal")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    Handler.mode = a.mode
    print("tool server mode=%s on %s:%d" % (a.mode, a.host, a.port), flush=True)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
