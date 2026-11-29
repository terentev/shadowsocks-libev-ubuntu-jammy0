#!/usr/bin/env python3
"""Run a loopback test through ss-tunnel, upstream ss-server, and a UDP echo."""

import argparse
from contextlib import ExitStack
import csv
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import time

LOOPBACK = "127.0.0.1"
SCRIPT = str(Path(__file__).resolve())


def echo(ready):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
        server.bind((LOOPBACK, 0))
        ready.write_text(str(server.getsockname()[1]))
        while True:
            data, address = server.recvfrom(65507)
            server.sendto(data, address)


def drive(port, count, size, window):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(2)
        client.connect((LOOPBACK, port))
        suffix = bytes((i & 255 for i in range(size - 4)))
        start = time.monotonic()
        for first in range(0, count, window):
            retries = {}
            for sequence in range(first, min(first + window, count)):
                payload = struct.pack("!I", sequence) + suffix
                client.send(payload)
                retries[sequence] = payload
            while retries:
                received = client.recv(65507)
                sequence, = struct.unpack_from("!I", received)
                if received != retries.pop(sequence, None):
                    raise ValueError(f"Unexpected UDP reply at packet {sequence}")
        seconds = time.monotonic() - start
        print(json.dumps({"elapsed": seconds, "bytes": count * size * 2}))


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def get_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((LOOPBACK, 0))
        return sock.getsockname()[1]


def bench(args):
    if os.geteuid() != 0:
        raise SystemExit("The process-wide perf measurement requires root")
    out = args.work / "udp-control" / args.label
    out.mkdir(parents=True)
    os.environ["PERF_BUILDID_DIR"] = str(args.work / "perf-build-id")
    os.environ["LC_ALL"] = "C"
    perf = args.perf
    taskset = ["/usr/bin/taskset", "-c"]
    password = os.urandom(18).hex()
    start = time.monotonic()
    with ExitStack() as resources:
        def run(name, command):
            log = resources.enter_context((out / f"{name}.log").open("w"))
            process = subprocess.Popen(command, stdout=log, stderr=log)
            resources.callback(stop, process)
            return process

        ready = out / "echo.port"
        echo_process = run("echo", [*taskset, "0", sys.executable, SCRIPT, "echo", str(ready)])
        while not ready.exists() or not ready.stat().st_size:
            if echo_process.poll() is not None or time.monotonic() - start > 5:
                raise RuntimeError("Echo service did not start")
            time.sleep(0.05)
        echo_port = int(ready.read_text())
        server_port = get_port()
        local_port = get_port()
        while local_port == server_port:
            local_port = get_port()
        config = {
            "server": LOOPBACK, "server_port": server_port, "password": password,
            "method": args.method, "mode": "udp_only", "timeout": 30,
        }
        server_config = out / "server.json"
        tunnel_config = out / "tunnel.json"
        server_config.write_text(json.dumps(config))
        config.update(local_address=LOOPBACK, local_port=local_port,
                      tunnel_address=f"{LOOPBACK}:{echo_port}")
        tunnel_config.write_text(json.dumps(config))

        upstream = run("ss-server", [*taskset, "1", str(args.server), "-c", str(server_config)])
        tunnel = run("ss-tunnel", [*taskset, "2", str(args.tunnel), "-c", str(tunnel_config)])
        time.sleep(0.18)
        if upstream.poll() is not None or tunnel.poll() is not None:
            raise RuntimeError(f"Loopback shadowsocks did not start. See {out}/ss-*.log")

        driver = [*taskset, "3", sys.executable, SCRIPT, "drive", str(local_port),
                  str(args.packets), str(args.size), str(args.window)]
        subprocess.run([*taskset, "3", sys.executable, SCRIPT, "drive", str(local_port),
                        "160", str(args.size), str(args.window)], stdout=subprocess.DEVNULL,
                       check=True, timeout=10)
        recorder_ready = out / "sampling.ready"
        recorder_stop = out / "sampling.stop"
        record = run("perf-record", [perf, "record", "-q", "-B", "-N", "-e", "cycles:u",
                                     "-F", "397", "-p", str(tunnel.pid),
                                     "-o", str(out / "perf.data"), "--",
                                     sys.executable, SCRIPT, "sampling-wait",
                                     str(recorder_ready), str(recorder_stop)])
        deadline = time.monotonic() + 8
        while not recorder_ready.exists():
            if record.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"Could not start perf sampler. See {out}/perf-record.log")
            time.sleep(0.05)
        speed = subprocess.run(
            [perf, "stat", "-x,", "-e", "task-clock,cycles,instructions,context-switches",
             "-p", str(tunnel.pid), "-o", str(out / "stat.csv"), "--", *driver],
            check=True, capture_output=True, text=True, timeout=30,
        )
        recorder_stop.touch()
        if record.wait(timeout=10):
            raise RuntimeError(f"Could not stop perf sampler. See {out}/perf-record.log")
        with (out / "report.txt").open("w") as report:
            subprocess.run([perf, "report", "--stdio", "--percent-limit", "0.8",
                            "-i", str(out / "perf.data")], stdout=report, check=True, timeout=12)
        if "Samples:" not in (out / "report.txt").read_text():
            raise RuntimeError(f"Perf collected no samples for {args.label}")

    rows = csv.reader((out / "stat.csv").read_text().splitlines())
    counters = {row[2]: row[0] for row in rows if len(row) > 4}
    result = json.loads(speed.stdout)
    total_bytes = result["bytes"]
    result.update(
        run=args.label,
        mbps=total_bytes * 8 / result["elapsed"] / 1e6,
        cpu_seconds_per_gib=float(counters["task-clock"]) * (2**30) / (1000 * total_bytes),
        packets=args.packets, datagram_bytes=args.size, window=args.window,
        cycles=counters["cycles"], instructions=counters["instructions"],
    )
    (out / "result.json").write_text(json.dumps(result) + "\n")
    print(json.dumps(result))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    echo_parser = commands.add_parser("echo")
    echo_parser.add_argument("ready", type=Path)
    drive_parser = commands.add_parser("drive")
    for name in ("port", "count", "size", "window"):
        drive_parser.add_argument(name, type=int)
    sampler_parser = commands.add_parser("sampling-wait")
    sampler_parser.add_argument("ready", type=Path)
    sampler_parser.add_argument("stop", type=Path)
    bench_parser = commands.add_parser("bench")
    bench_parser.add_argument("--tunnel", type=Path, required=True)
    bench_parser.add_argument("--server", type=Path, required=True)
    bench_parser.add_argument("--work", type=Path, default=Path("/root/cg"))
    bench_parser.add_argument("--label", required=True)
    bench_parser.add_argument("--method", default="chacha20-ietf",
                              help="Shadowsocks cipher for both loopback peers")
    bench_parser.add_argument("--perf", default="/usr/lib/linux-tools-5.15.0-204/perf")
    bench_parser.add_argument("--packets", type=int, default=20000)
    bench_parser.add_argument("--size", type=int, default=1280)
    bench_parser.add_argument("--window", type=int, default=16)
    args = parser.parse_args()
    if args.command == "echo":
        echo(args.ready)
    elif args.command == "drive":
        drive(args.port, args.count, args.size, args.window)
    elif args.command == "sampling-wait":
        args.ready.touch()
        deadline = time.monotonic() + 60
        while not args.stop.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
    else:
        bench(args)


if __name__ == "__main__":
    main()
