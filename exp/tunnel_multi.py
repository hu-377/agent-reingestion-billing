#!/usr/bin/env python3
"""Local TCP forward for multiple cloud tool-server ports."""
import os
import paramiko
import socket
import threading
import time

HOST = os.environ.get("DOW_HOST", "")
USER = "root"
PASSWORD = os.environ.get("DOW_PASSWORD", "")
PORT_MAP = [(18081, 18081), (18082, 18082)]

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, 22, USER, PASSWORD, timeout=20,
               allow_agent=False, look_for_keys=False)
transport = client.get_transport()


def forward(lport, rport):
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", lport))
    listener.listen(20)
    print("tunnel %d -> %d ready" % (lport, rport), flush=True)
    def handle(conn):
        try:
            chan = transport.open_channel("direct-tcpip", ("127.0.0.1", rport),
                                          conn.getpeername())
            def a2b():
                while True:
                    try:
                        d = conn.recv(65536)
                        if not d: break
                        chan.sendall(d)
                    except Exception: break
            def b2a():
                while True:
                    try:
                        d = chan.recv(65536)
                        if not d: break
                        conn.sendall(d)
                    except Exception: break
            ta = threading.Thread(target=a2b, daemon=True)
            tb = threading.Thread(target=b2a, daemon=True)
            ta.start(); tb.start(); ta.join(); tb.join()
        except Exception as e:
            print("ch err:", e, flush=True)
        finally:
            try: conn.close()
            except Exception: pass
    while True:
        conn, _ = listener.accept()
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


for lp, rp in PORT_MAP:
    threading.Thread(target=forward, args=(lp, rp), daemon=True).start()
while True:
    time.sleep(1)
