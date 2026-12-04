#!/usr/bin/env python3
"""Open an interactive SSH shell to the cloud host and render it in a console.

The console shows the real remote prompt and the real command output from the
server; keystrokes are injected by this script so the session is reproducible.
"""
import os
import sys
import time

import paramiko

HOST = os.environ.get("DOW_HOST", "")
USER = "root"
PWD = os.environ.get("DOW_PASSWORD", "")

os.system("title remote-tool-server")

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, 22, USER, PWD, timeout=20,
               allow_agent=False, look_for_keys=False)
chan = client.invoke_shell(term="xterm", width=112, height=44)
time.sleep(1.5)


def drain():
    buf = ""
    while chan.recv_ready():
        buf += chan.recv(65535).decode("utf-8", "replace")
    return buf


sys.stdout.write(drain())
sys.stdout.flush()

cmds = [
    "hostname; uname -r",
    "ls -l /opt/dow-lab/",
    "ps -ef | grep '[t]ool_server' | awk '{print $2, $8, $9, $10, $11}'",
    "ss -lntp | grep 1808 | sed 's/users:.*pid=/pid=/' | cut -c1-88",
    "curl -s http://127.0.0.1:18080/health; echo",
]

for cmd in cmds:
    chan.send(cmd + "\n")
    time.sleep(1.6)
    sys.stdout.write(drain())
    sys.stdout.flush()

while True:
    time.sleep(0.5)
    chunk = drain()
    if chunk:
        sys.stdout.write(chunk)
        sys.stdout.flush()
