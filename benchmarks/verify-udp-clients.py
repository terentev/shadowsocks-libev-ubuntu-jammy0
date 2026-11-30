"""Check batched UDP replies from an unmodified Shadowsocks server."""
import argparse
import os
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager

HOST = "127.0.0.1"


def udp_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, 0))
    sock.settimeout(4)
    return sock


def port():
    with udp_socket() as sock:
        return sock.getsockname()[1]


@contextmanager
def daemon(command):
    with subprocess.Popen(command, stdout=subprocess.DEVNULL) as process:
        try:
            time.sleep(0.25)
            if process.poll() is not None:
                raise RuntimeError("Could not start test process")
            yield
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=3)


def echo(sock, count):
    for _ in range(count):
        payload, sender = sock.recvfrom(4096)
        sock.sendto(payload, sender)


def verify(tunnel, server, method):
    with ExitStack() as scope:
        target = scope.enter_context(udp_socket())
        clients = [scope.enter_context(udp_socket()) for _ in range(3)]
        server_port, local_port = port(), port()
        while local_port == server_port:
            local_port = port()
        auth = ["-k", os.urandom(24).hex(), "-m", method, "-U"]
        scope.enter_context(daemon([server, "-s", HOST, "-p", str(server_port), *auth]))
        scope.enter_context(daemon([tunnel, "-s", HOST, "-p", str(server_port), "-b", HOST,
                                    "-l", str(local_port), "-L", f"{HOST}:{target.getsockname()[1]}", *auth]))
        pool = scope.enter_context(ThreadPoolExecutor(max_workers=1))
        rounds = (1, 8, 17, 3, 12)
        job = pool.submit(echo, target, sum(rounds) * len(clients))
        for n in rounds:
            pending = [set() for _ in clients]
            for i in range(n):
                for number, client in enumerate(clients):
                    length = (1, 63, 64, 255, 1200, 1280, 1350)[(i + number) % 7]
                    data = bytes([number, i]) + os.urandom(length)
                    pending[number].add(data)
                    client.sendto(data, (HOST, local_port))
            for client, replies in zip(clients, pending):
                while replies:
                    data, peer = client.recvfrom(4096)
                    if peer != (HOST, local_port) or data not in replies:
                        raise ValueError("Unexpected reply or client mapping")
                    replies.remove(data)
        job.result(timeout=4)
    print(f"Verified {method} with three interleaved UDP clients", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tunnel", required=True)
    parser.add_argument("--server", required=True)
    args = parser.parse_args()
    for cipher in ("chacha20-ietf", "chacha20-ietf-poly1305", "aes-128-gcm", "aes-128-ctr"):
        verify(args.tunnel, args.server, cipher)
