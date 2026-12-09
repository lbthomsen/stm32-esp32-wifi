#!/usr/bin/env python3
"""
wifi_bench.py - benchmark an STM32 Wi-Fi example (ESP-AT or ESP-Hosted).

Talks to the /bench/... HTTP service both examples have (see bench.h):
  ping           ICMP round trip at a few payload sizes (system ping)
  http latency   connect time and full GET /bench/tx?n=0 transaction time
  tx             GET /bench/tx?n=N: STM32 -> PC throughput, pattern checked here
  rx             POST /bench/rx?n=N: PC -> STM32 throughput, checked on the STM32
  stats          /bench/stats before and after: boot timing, SPI clock, error counters

Usage: wifi_bench.py <ip> [--label esp_at] [--json out.json] [--quick]
"""

import argparse
import json
import re
import socket
import statistics
import subprocess
import sys
import time

PORT = 80
TIMEOUT = 30.0


def pattern(start, length):
    """The test data: printable ASCII '!'..'~', period 94 (bench_pattern())."""
    period = bytes(range(33, 33 + 94))
    rep = period * ((start % 94 + length) // 94 + 2)
    off = start % 94
    return rep[off:off + length]


def recv_all(sock):
    chunks = []
    while True:
        b = sock.recv(65536)
        if not b:
            break
        chunks.append(b)
    return b"".join(chunks)


def split_http(raw):
    head, _, body = raw.partition(b"\r\n\r\n")
    status = head.split(b"\r\n", 1)[0].decode(errors="replace")
    return status, body


def get_stats(host):
    with socket.create_connection((host, PORT), timeout=TIMEOUT) as s:
        s.sendall(b"GET /bench/stats HTTP/1.0\r\n\r\n")
        status, body = split_http(recv_all(s))
    if "200" not in status:
        raise RuntimeError(f"/bench/stats: {status}")
    out = {}
    for line in body.decode().splitlines():
        k, _, v = line.partition("=")
        out[k] = int(v) if re.fullmatch(r"-?\d+", v) else v
    return out


def run_ping(host, size, count, interval):
    cmd = ["ping", "-n", "-c", str(count), "-i", str(interval), "-s", str(size), "-W", "2", host]
    p = subprocess.run(cmd, capture_output=True, text=True)
    rtts = [float(m) for m in re.findall(r"time=([\d.]+) ms", p.stdout)]
    if not rtts:
        return {"size": size, "sent": count, "received": 0}
    diffs = [abs(a - b) for a, b in zip(rtts, rtts[1:])]
    srt = sorted(rtts)
    return {
        "size": size,
        "sent": count,
        "received": len(rtts),
        "loss_pct": 100.0 * (count - len(rtts)) / count,
        "min": min(rtts),
        "avg": statistics.mean(rtts),
        "median": statistics.median(rtts),
        "p95": srt[int(0.95 * (len(srt) - 1))],
        "max": max(rtts),
        "stdev": statistics.pstdev(rtts),
        "jitter": statistics.mean(diffs) if diffs else 0.0,  # mean |consecutive difference| (RFC 3550 style)
    }


def http_latency(host, count):
    connect_ms, total_ms, fails = [], [], 0
    for _ in range(count):
        try:
            t0 = time.perf_counter()
            s = socket.create_connection((host, PORT), timeout=TIMEOUT)
            t1 = time.perf_counter()
            s.sendall(b"GET /bench/tx?n=0 HTTP/1.0\r\n\r\n")
            status, _ = split_http(recv_all(s))
            t2 = time.perf_counter()
            s.close()
            if "200" not in status:
                fails += 1
                continue
            connect_ms.append((t1 - t0) * 1000)
            total_ms.append((t2 - t0) * 1000)
        except OSError:
            fails += 1
        time.sleep(0.02)

    def summ(v):
        return {"min": min(v), "median": statistics.median(v), "avg": statistics.mean(v), "max": max(v)} if v else {}

    return {"count": count, "failures": fails, "connect_ms": summ(connect_ms), "transaction_ms": summ(total_ms)}


def bench_tx(host, n):
    """STM32 -> PC. Time from sending the request to the last byte."""
    t0 = time.perf_counter()
    with socket.create_connection((host, PORT), timeout=TIMEOUT) as s:
        s.sendall(f"GET /bench/tx?n={n} HTTP/1.0\r\n\r\n".encode())
        raw = b""
        t_first = None
        chunks = []
        while True:
            b = s.recv(65536)
            if not b:
                break
            if t_first is None:
                t_first = time.perf_counter()
            chunks.append(b)
        t1 = time.perf_counter()
    raw = b"".join(chunks)
    status, body = split_http(raw)
    bad = sum(1 for a, b in zip(body, pattern(0, len(body))) if a != b) if body else 0
    secs = t1 - t0
    return {
        "dir": "tx", "bytes": n, "received": len(body), "bad": bad, "ok": "200" in status and len(body) == n and bad == 0,
        "secs": secs, "mbit_s": len(body) * 8 / secs / 1e6,
        "first_byte_ms": (t_first - t0) * 1000 if t_first else None,
    }


def bench_rx(host, n):
    """PC -> STM32. Time from connect to the STM32's reply (sent after the last byte)."""
    data = pattern(0, n)
    t0 = time.perf_counter()
    with socket.create_connection((host, PORT), timeout=TIMEOUT) as s:
        s.sendall(f"POST /bench/rx?n={n} HTTP/1.0\r\nContent-Length: {n}\r\n\r\n".encode())
        s.sendall(data)
        raw = recv_all(s)
        t1 = time.perf_counter()
    status, body = split_http(raw)
    m = re.match(rb"rx (\d+) (\d+) (\d+)", body)
    got, stm_ms, bad = (int(x) for x in m.groups()) if m else (0, 0, -1)
    secs = t1 - t0
    return {
        "dir": "rx", "bytes": n, "received": got, "bad": bad, "ok": "200" in status and got == n and bad == 0,
        "secs": secs, "mbit_s": n * 8 / secs / 1e6,
        "stm32_ms": stm_ms, "stm32_mbit_s": (got * 8 / stm_ms / 1e3) if stm_ms else None,
    }


def throughput(host, sizes, repeats):
    out = []
    for fn in (bench_tx, bench_rx):
        for n in sizes:
            runs = []
            for _ in range(repeats):
                try:
                    runs.append(fn(host, n))
                except OSError as e:
                    runs.append({"dir": fn.__name__[-2:], "bytes": n, "ok": False, "error": str(e)})
                time.sleep(0.2)
            good = [r["mbit_s"] for r in runs if r.get("ok")]
            out.append({
                "dir": fn.__name__[-2:], "bytes": n, "runs": runs, "good": len(good), "repeats": repeats,
                "mbit_s_median": statistics.median(good) if good else None,
                "mbit_s_max": max(good) if good else None,
            })
            print(f"  {out[-1]['dir']} {n:>8} B: " +
                  (f"{out[-1]['mbit_s_median']:.3f} Mbit/s median, {len(good)}/{repeats} ok" if good else "FAILED"),
                  flush=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("host")
    ap.add_argument("--label", default="")
    ap.add_argument("--json", help="write all results here")
    ap.add_argument("--quick", action="store_true", help="fewer pings and repeats")
    ap.add_argument("--only", choices=["ping", "latency", "throughput"], action="append",
                    help="run only these parts (repeatable)")
    a = ap.parse_args()
    parts = a.only or ["ping", "latency", "throughput"]

    pings = 50 if a.quick else 500
    repeats = 2 if a.quick else 5
    sizes = [16 * 1024, 256 * 1024, 1024 * 1024]

    res = {"label": a.label, "host": a.host, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    res["stats_before"] = get_stats(a.host)
    sb = res["stats_before"]
    print(f"{sb.get('mode')} at {a.host}: SPI {sb.get('spi_hz', 0) / 1e6:.2f} MHz, RSSI {sb.get('rssi')} dBm, "
          f"ready {sb.get('esp_ready_ms')} ms, joined {sb.get('wifi_joined_ms')} ms, IP {sb.get('got_ip_ms')} ms",
          flush=True)

    if "ping" in parts:
        res["ping"] = []
        for size in (56, 512, 1400):
            r = run_ping(a.host, size, pings, 0.05)
            res["ping"].append(r)
            if r["received"]:
                print(f"  ping {size:>4} B: min {r['min']:.1f} avg {r['avg']:.1f} median {r['median']:.1f} "
                      f"p95 {r['p95']:.1f} max {r['max']:.1f} ms, jitter {r['jitter']:.2f} ms, "
                      f"loss {r['loss_pct']:.1f}%", flush=True)
            else:
                print(f"  ping {size:>4} B: no replies", flush=True)

    if "latency" in parts:
        res["http_latency"] = http_latency(a.host, 20 if a.quick else 100)
        h = res["http_latency"]
        if h["transaction_ms"]:
            print(f"  http: connect median {h['connect_ms']['median']:.1f} ms, transaction median "
                  f"{h['transaction_ms']['median']:.1f} ms (min {h['transaction_ms']['min']:.1f}, "
                  f"max {h['transaction_ms']['max']:.1f}), {h['failures']} failures", flush=True)

    if "throughput" in parts:
        res["throughput"] = throughput(a.host, sizes, repeats)

    res["stats_after"] = get_stats(a.host)
    deltas = {k: res["stats_after"][k] - sb[k] for k in sb
              if isinstance(sb[k], int) and k.startswith(("err_", "stale", "rx_deferred", "spi_"))}
    res["stats_delta"] = deltas
    print("  counters during run: " + ", ".join(f"{k} +{v}" for k, v in deltas.items()), flush=True)

    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
