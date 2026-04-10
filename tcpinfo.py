#!/usr/bin/env python3
import os
import re
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

path = sys.argv[1] if len(sys.argv) >= 2 else "."
logfile = os.path.join(path, "ss_tcpinfo.log")
out_dir = os.path.join(path, "analyze_log")
os.makedirs(out_dir, exist_ok=True)

if not os.path.exists(logfile):
    print(f"[WARN] Missing {logfile}", file=sys.stderr)
    sys.exit(0)

times = []
cwnds = []
rtts = []

current_time = None
best_entry = None

def parse_metrics(line):
    cwnd = None
    rtt = None
    bytes_sent = -1

    m = re.search(r"cwnd:(\d+)", line)
    if m:
        cwnd = int(m.group(1))

    m = re.search(r"rtt:([0-9.]+)", line)
    if m:
        rtt = float(m.group(1))

    m = re.search(r"bytes_sent:(\d+)", line)
    if m:
        bytes_sent = int(m.group(1))

    return cwnd, rtt, bytes_sent

def flush_best():
    if best_entry is not None:
        times.append(best_entry["time"])
        cwnds.append(best_entry["cwnd"])
        rtts.append(best_entry["rtt"])

with open(logfile) as f:
    for line in f:
        line = line.strip()

        if re.match(r"^\d+\.\d+$", line):
            flush_best()
            current_time = float(line)
            best_entry = None
            continue

        if "cwnd:" in line and "rtt:" in line:
            cwnd, rtt, bytes_sent = parse_metrics(line)
            if cwnd is None or rtt is None or current_time is None:
                continue

            if best_entry is None or bytes_sent > best_entry["bytes_sent"]:
                best_entry = {
                    "time": current_time,
                    "cwnd": cwnd,
                    "rtt": rtt,
                    "bytes_sent": bytes_sent,
                }

flush_best()

if not times:
    print("[WARN] No valid TCP info data found", file=sys.stderr)
    sys.exit(0)

t0 = times[0]
times = [t - t0 for t in times]

cwnd_pairs = sorted(zip(times, cwnds), key=lambda x: x[0])
times_cwnd, cwnds = zip(*cwnd_pairs)
times_cwnd = list(times_cwnd)
cwnds = list(cwnds)

rtt_pairs = sorted(zip(times, rtts), key=lambda x: x[0])
times_rtt, rtts = zip(*rtt_pairs)
times_rtt = list(times_rtt)
rtts = list(rtts)

def save_full_graph(x, y, ylabel, title, filename):
    plt.figure(figsize=(14, 5))
    plt.plot(x, y, linewidth=1)
    plt.scatter(x, y, s=10)
    plt.xlabel("Time (s)")
    plt.ylabel(ylabel)
    plt.title(title)
    plt.grid()
    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, filename), dpi=150, bbox_inches="tight")
    plt.close()

def save_split_graphs(x, y, ylabel, title_prefix, file_prefix, window=50, tick=1):
    if not x:
        return

    max_time = max(x)
    start = 0

    while start < max_time:
        end = min(start + window, max_time)

        xs = []
        ys = []
        for tx, ty in zip(x, y):
            if start <= tx <= end:
                xs.append(tx)
                ys.append(ty)

        if xs:
            plt.figure(figsize=(18, 5))
            plt.plot(xs, ys, linewidth=1)
            plt.scatter(xs, ys, s=10)
            plt.xlim(start, end)

            ax = plt.gca()
            ax.xaxis.set_major_locator(MultipleLocator(tick))
            plt.xticks(rotation=90, fontsize=8)

            plt.xlabel("Time (s)")
            plt.ylabel(ylabel)
            plt.title(f"{title_prefix} ({start:.0f}-{end:.0f}s)")
            plt.grid()
            plt.tight_layout()
            plt.savefig(
                os.path.join(out_dir, f"{file_prefix}_{int(start)}_{int(end)}.png"),
                dpi=150,
                bbox_inches="tight"
            )
            plt.close()

        start += window

save_full_graph(times_cwnd, cwnds, "cwnd", "cwnd over Time", "cwnd.png")
save_full_graph(times_rtt, rtts, "RTT (ms)", "TCP RTT over Time", "tcp_rtt.png")

save_split_graphs(times_cwnd, cwnds, "cwnd", "cwnd over Time", "cwnd", window=50, tick=1)
save_split_graphs(times_rtt, rtts, "RTT (ms)", "TCP RTT over Time", "tcp_rtt", window=50, tick=1)