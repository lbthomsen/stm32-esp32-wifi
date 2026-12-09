#!/usr/bin/env python3
"""
boot_times.py - reset the F407 N times and collect boot-to-IP timing.

Each round resets the F407 over SWD (OpenOCD "reset run"; the F407 resets the
ESP through EN at start-up), waits until /bench/stats answers and records the
esp_ready_ms / wifi_joined_ms / got_ip_ms marks (HAL ticks since the F407
reset) plus how long the PC waited for the first HTTP answer.

Usage: boot_times.py <ip> [-n 5] [--json out.json] [--swd-khz 480]
"""

import argparse
import json
import statistics
import subprocess
import sys
import time

from wifi_bench import get_stats


def reset_f407(khz):
    subprocess.run(["openocd", "-f", "interface/stlink.cfg", "-f", "target/stm32f4x.cfg",
                    "-c", f"adapter speed {khz}", "-c", "init; reset run; exit"],
                   capture_output=True, timeout=60, check=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host")
    ap.add_argument("-n", type=int, default=5)
    ap.add_argument("--json")
    ap.add_argument("--swd-khz", type=int, default=480)
    a = ap.parse_args()

    rounds = []
    for i in range(a.n):
        reset_f407(a.swd_khz)
        t0 = time.monotonic()
        st = None
        while time.monotonic() - t0 < 60:
            try:
                st = get_stats(a.host)
                if st.get("uptime_ms", 10**9) < 60000 and st.get("got_ip_ms"):
                    break
            except OSError:
                pass
            st = None
            time.sleep(0.2)
        if not st:
            print(f"{i}: no answer within 60 s", flush=True)
            rounds.append(None)
            continue
        r = {k: st[k] for k in ("esp_ready_ms", "wifi_joined_ms", "got_ip_ms")}
        r["pc_first_answer_s"] = round(time.monotonic() - t0, 2)
        rounds.append(r)
        print(f"{i}: {r}", flush=True)
        time.sleep(2)

    good = [r for r in rounds if r]
    summary = {k: {"median": statistics.median(r[k] for r in good), "min": min(r[k] for r in good),
                   "max": max(r[k] for r in good)} for k in ("esp_ready_ms", "wifi_joined_ms", "got_ip_ms")} if good else {}
    print("summary:", summary)
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"rounds": rounds, "summary": summary}, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
