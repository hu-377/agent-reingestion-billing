#!/usr/bin/env python3
"""Local TCP forward: 127.0.0.1:18080 -> cloud host 127.0.0.1:18080."""
import os
import paramiko
import socket
import threading

HOST = os.environ.get("DOW_HOST", "")
USER = "root"
PASSWORD = os.environ.get("DOW_PASSWORD", "")
LOCAL_PORT = 18080
REMOTE_PORT = 18080

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, 22, USER, PASSWORD, timeout=20,
               allow_agent=False, look_for_keys=False)
transport = client.get_transport()

listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", LOCAL_PORT))
listener.listen(20)
print("tunnel ready 127.0.0.1:%d -> %s:%d" % (LOCAL_PORT, HOST, REMOTE_PORT), flush=True)


def handle(conn):
    try:
        chan = transport.open_channel("direct-tcpip", ("127.0.0.1", REMOTE_PORT),
                                      conn.getpeername())
        def a2b():
            while True:
                try:
                    data = conn.recv(65536)
                    if not data:
                        break
                    chan.sendall(data)
                except Exception:
                    break
            try:
                chan.shutdown_write()
            except Exception:
                pass
        def b2a():
            while True:
                try:
                    data = chan.recv(65536)
                    if not data:
                        break
                    conn.sendall(data)
                except Exception:
                    break
            try:
                conn.shutdown(socket.SHUT_WR)
            except Exception:
                pass
        ta = threading.Thread(target=a2b, daemon=True)
        tb = threading.Thread(target=b2a, daemon=True)
        ta.start(); tb.start(); ta.join(); tb.join()
    except Exception as e:
        print("channel error:", e, flush=True)
    finally:
        try:
            conn.close()
        except Exception:
            pass


while True:
    conn, addr = listener.accept()
    threading.Thread(target=handle, args=(conn,), daemon=True).start()
